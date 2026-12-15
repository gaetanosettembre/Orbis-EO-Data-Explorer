# Project brief — **Orbis** · EO Data Explorer

> Working name: **Orbis** (keep it configurable in one place; the user may rename it).
> UI, code, comments and docs: **English**. Talk to the user in **Italian**.

## 1. Goal

Build a local web application that answers one question: **"Which satellite images do I have, where are they on Earth, and where are they stored?"**

The app scans folders on the local disk and on a network NAS, indexes the original satellite products it finds, and shows their footprints on an interactive globe, with search and filter panels at the sides.

The first (and for now only) supported mission is **PRISMA** (ASI), with original products in `.he5` (HDF-EOS5) format, either loose or inside `.zip` archives. The architecture **must** make it easy to add other missions later (e.g. EnMAP, Sentinel-2, Landsat, CHIME) without touching the core.

## 2. Context and constraints

- **Host:** a Windows workstation on a corporate network (full admin rights; anything can be installed). It must also run on **macOS** (developer machine). All code must be cross-platform: use `pathlib`, never hard-code separators, and test path handling on both OSes.
- **NAS access:** via UNC paths such as `\\NASCTO\share\...` (and sometimes a direct Ethernet link). On macOS, the equivalent is an SMB mount under `/Volumes/...`. UNC paths must work natively; do not require mapped drive letters.
- **Users:** no authentication, no user management. Whoever opens the app uses it. The server binds to `127.0.0.1` by default. A config option allows binding to `0.0.0.0` so colleagues on the corporate LAN can open it in their browser; document that this exposes the app without authentication.
- **Scale:** today tens of scenes, realistically never more than a few thousand. **Do not over-engineer:** no Postgres, no message queues, no microservices.
- **Data safety — hard rule:** the app is **strictly read-only** on data folders. It must never move, rename, modify, extract into, or delete anything inside a scanned source. Caches and the index live in the app's own data directory.
  - **Single exception (approved for Phase 6):** deleting a *duplicate copy* of a product, only when the user asks for it explicitly in the Duplicates page, only in sources where the user has switched on "Allow deleting duplicates here" (off by default), only from the machine Orbis runs on, never the last remaining copy, and only after re-checking that the copy being kept exists and is readable and that the file being deleted is still the one indexed. Local files go to the Trash / Recycle Bin; permanent deletion on network shares needs its own confirmation. Every deletion is logged. Scanning itself stays strictly read-only.
- **Internet:** online by default (for the basemap), but the app must stay usable offline (see §5.2).

## 3. Tech stack (decided)

- **Backend:** Python ≥ 3.11, **FastAPI**, **SQLite** (standard library `sqlite3` or SQLModel/SQLAlchemy — your choice, keep it simple), `h5py` for HDF5 metadata, `watchdog` for the optional watcher. Packaging with `pyproject.toml` (prefer `uv`).
- **Frontend:** **React + TypeScript** (Vite). Globe: **MapLibre GL JS** with the **globe projection** (lightweight; switches between globe and flat map). No CesiumJS.
- **Single process in production:** FastAPI serves the built frontend as static files, so the user runs one command (e.g. `orbis serve`) and opens the browser.
- **Quality:** `pytest`, `ruff` (lint + format), TypeScript strict mode, ESLint. GitHub repository with a CI workflow (lint + tests on Windows and macOS runners). No Docker.

## 4. Data model and multi-mission architecture

### 4.1 Reader plugins
Define a `MissionReader` interface (Python `Protocol` or ABC). Each mission is one module that registers itself in a registry:

```text
can_handle(path) -> bool             # fast check, based on filename/extension only
parse_filename(path) -> partial info # mission, product level, acquisition start/stop, product ID
read_metadata(path) -> SceneRecord   # light read of headers/attributes ONLY (see 4.3)
```

Adding a mission = adding one reader module plus tests. The mission selector in the UI is populated from the missions that actually appear in the index.

### 4.2 SceneRecord (STAC-inspired)
Model each scene loosely on a **STAC Item** so a STAC export can be added later at no cost (export is **not** in scope now). Fields to cover at minimum:

- `product_id` (filename stem without extension, used for deduplication)
- `mission`, `platform`/`instrument` where known, `product_level` (L0/L1/L2B/L2C/L2D…), `processing` variant if encoded in the filename
- `datetime_start`, `datetime_end` (UTC)
- `geometry` (simplified footprint polygon, GeoJSON, EPSG:4326) + `bbox`; a flag `geometry_source` = `footprint` | `bbox` | `none`
- `cloud_cover` (%, nullable)
- any other cheap metadata (sun/view angles, orbit info, processor version…) in a free-form `properties` JSON column
- one or more **file locations**: `source_id`, absolute path, relative path from the source root, container type (`he5` | `zip`), file size, mtime, last-seen timestamp, `reachable` flag

### 4.3 "Light read only" rule
The user wants everything obtainable **without processing the image data**. Concretely:
- **Allowed:** filename parsing, filesystem stats, HDF5 global/group **attributes**, and reading the **geolocation arrays** (lat/lon) to build the footprint. Those arrays are small compared with the cube.
- **Not allowed:** reading the spectral cube, computing products, generating quicklooks.
- `cloud_cover`: use it only if it is available as an attribute. If it would require computing a statistic from a mask, leave it `null` for now and note it as a v2 option.

### 4.4 PRISMA reader specifics
- Filenames look like `PRS_<LEVEL>_STD[_OFFL]_<YYYYMMDDhhmmss>_<YYYYMMDDhhmmss>_<NNNN>.he5|.zip`. Parse level, start/stop time and product ID from the filename. Write the regex defensively and cover it with tests that include variants.
- **Do not guess the HDF5 internal structure.** First write `scripts/inspect_he5.py`, which dumps the full group tree, datasets (shape/dtype only) and all attributes of a file to JSON/text. **Ask the user for the path to real test files** (he has samples of several levels on his PC) and run the script on them. Then base the reader on what you actually find. Known starting points to verify:
  - geolocation lives under `HDFEOS/SWATHS/PRS_<LEVEL>_.../Geolocation Fields/` (e.g. `Latitude_VNIR`/`Longitude_VNIR` for L1, `Latitude`/`Longitude` for L2B/L2C);
  - L2D has corner coordinates as global attributes (e.g. `Product_ULcorner_lat/long`…) and an EPSG code;
  - global attributes such as `Product_StartTime`, `Processing_Level`, sun angles and possibly cloud-related fields.
- **Footprint:** take the outer boundary of the lat/lon grid (edges only, not the full grid), build a polygon, simplify it (e.g. shapely `simplify` to ~100 vertices), and handle antimeridian crossing. Fallback chain: footprint → bbox from corner attributes → `none` (the scene stays visible in the list, flagged "no geometry").
- **ZIP archives:** list the members with `zipfile` and find the `.he5` inside. Try to open it with `h5py` through a file-like object, without extracting to disk. If that is too slow or fails, fall back to filename-only metadata (`geometry_source = none`) and log why. Never extract into the source folder. If a temp extraction is ever needed, use the app's cache directory and delete it right after. Indexing happens once per file (incremental), so a slow first read is acceptable if it runs in the background with progress.

### 4.5 Deduplication
- Group locations by `product_id`: one scene, many locations (e.g. a copy on the PC and on the NAS).
- **Explicitly flag** the case "same filename stem, different extension" (e.g. `X.he5` and `X.zip`). Show a badge on the scene and a "Duplicates" view that lists all groups with more than one location.

## 5. Features (MVP scope)

### 5.1 Sources and indexing
- Configure one or more **sources** (name + root path, local or UNC). CRUD from the UI and from a config file.
- **Manual scan** button, per source or all. The scan is **incremental**: new or changed files are detected via path + size + mtime, removed files are marked missing, and unchanged files are skipped. It runs in the background with live progress (files seen / indexed / errors) via polling or SSE.
- A source that is unreachable (NAS offline, VPN down) keeps its scenes in the index, marked **"not reachable"**; it does not wipe them.
- **Optional watcher** (off by default, configurable per source, recommended only for local folders) that triggers an incremental index of new files.
- A per-file error log visible in the UI (corrupt file, unreadable zip, parse failure).
- A CLI is also available: `orbis scan [--source NAME]`, `orbis serve`.

### 5.2 Globe
- A MapLibre globe in the centre showing every scene footprint, **coloured by product level** with a legend. A subtle hover highlight shows a tooltip with product ID and date.
- **Click on the map** → side panel listing **all scenes under that point** (overlaps are common, e.g. repeated acquisitions on the same lake). Selecting one opens the detail view and highlights/zooms to its footprint.
- **Basemap:** an online raster/vector basemap by default (OSM or similar, attribution shown). **Offline fallback:** a bundled low-resolution basemap (e.g. Natural Earth land/coastlines/borders as GeoJSON or a local PMTiles file) that is used automatically when online tiles fail, with a manual toggle.

### 5.3 Search and filter panel (side)
- **Mission** selector (only PRISMA for now)
- **Product level** (multi-select)
- **Date range** (acquisition start)
- **Cloud cover** range, with an option to include or exclude scenes where it is unknown
- **Source** (PC / NAS / …) and **reachability**
- Free-text search on product ID/filename
- Results list in sync with the globe (filtering updates both). Clicking a result flies to it. The result count is always visible.

### 5.4 Scene detail panel
Show everything the light read produced: filename, product ID, mission, level, start/stop datetime, cloud cover, footprint source, all extra properties. Also show **every location** with full path, source, container type, size, and reachable flag. Actions:
- **Copy path** (primary action)
- **Open containing folder**: works only when the browser runs on the same machine as the server; hide or disable it for remote clients and explain why.

## 6. Explicitly out of scope (v2+ — do not build, but do not block)
Quicklooks/thumbnails, drawing or uploading an AOI for spatial filtering, timeline/histogram, any export (CSV/GeoJSON/STAC), user accounts, indexing of derived products (GeoTIFFs, masks, processed outputs), computing cloud cover from masks.

## 7. Work plan — phases with acceptance criteria

Work in phases. **At the start of each phase, propose a short plan and wait for my OK. At the end of each phase, show a summary and how to try it.** Commit in small, meaningful steps.

**Phase 0 — Scaffold**
Monorepo (`backend/`, `frontend/`, `scripts/`, `docs/`), pyproject + uv, Vite React TS, ruff/ESLint, pytest, GitHub Actions CI matrix (windows-latest, macos-latest), README with setup.
✅ `uv run pytest` and `npm run build` pass locally and in CI.

**Phase 1 — PRISMA reader + index (no UI)**
`inspect_he5.py`, run on the user's real files (ask for paths). Reader plugin + registry, SQLite schema + migrations (simple versioned SQL is fine), incremental scanner, dedup, CLI `orbis scan`. Tests use **synthetic HDF5 fixtures generated in code** that mirror the real structure (tiny arrays), plus zip variants, a corrupt file, and duplicate cases. Never commit real data.
✅ Scanning a folder with mixed `.he5`/`.zip` (including duplicates and a corrupt file) produces correct records, footprints and flags. A second scan with no changes is near-instant. Removing a file marks it missing.

**Phase 2 — API**
FastAPI endpoints: sources CRUD, scan start/status/progress, scenes query (all filters from §5.3, returning GeoJSON FeatureCollection), scenes at point, scene detail, duplicates, errors, health. OpenAPI documented.
✅ API tests cover every filter and edge case (null cloud cover, no geometry, unreachable source).

**Phase 3 — Frontend MVP**
Layout: filters on the left, globe in the centre, results/detail on the right. Everything in §5.2–5.4. Sources page with scan button and progress. Error log view. Duplicates view.
✅ On the user's test data, every scene appears in the right place. Filters work. Click-to-list and the detail panel work. Copy path works.

**Phase 4 — Hardening and delivery**
Optional watcher, offline basemap fallback, LAN-binding option, Windows and macOS launch scripts (`start.bat` / `start.command`), optional "run at login" instructions for Windows (run as the logged-in user so UNC credentials work — not as a SYSTEM service). User docs (install, add a source, scan, add a new mission reader).
✅ Fresh install on a clean Windows machine following only the README works end-to-end against a `\\NASCTO\...` path.

## 8. Working rules for you (the agent)
- When you need real PRISMA files, **ask me for the path**; I will tell you where they are. Do not invent metadata structures; verify them on the files.
- Prefer boring, well-maintained libraries. Keep dependencies few.
- Keep the core mission-agnostic: no PRISMA-specific code outside the PRISMA reader.
- Log clearly (structured logging); never crash a whole scan because of one bad file.
- If a requirement is ambiguous or conflicts with a technical limitation, stop and ask me rather than guessing.
- Start now: read this brief, then propose the plan for **Phase 0 and Phase 1**.
