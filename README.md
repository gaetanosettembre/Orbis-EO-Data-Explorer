# Orbis · EO Data Explorer

A local web app that answers one question: **which satellite images do I have, where are
they on Earth, and where are they stored?**

Orbis scans folders on local disks and network shares (including UNC paths such as
`\\NAS\share\...`), indexes the original satellite products it finds, and shows their
footprints on an interactive globe. It is **read-only** on scanned folders, with one opt-in
exception: deleting extra copies of a product, only in folders where you allow it and only
after you confirm. The index and caches live in Orbis's own data directory.

![Orbis: scenes on a globe, filters on the left, acquisition timeline and results on the right](docs/images/explore.jpg)

*Demo index of synthetic PRISMA test files plus DLR's public EnMAP example. Imagery: Sentinel-2 cloudless 2016 by EOX.*

Supported missions:

- **PRISMA** L1, L2B, L2C, L2D (`.he5`, loose or inside `.zip`); see
  [`docs/prisma-structure.md`](docs/prisma-structure.md).
- **EnMAP** L1B, L1C, L2A (zipped with any file name, or unpacked); see
  [`docs/enmap-structure.md`](docs/enmap-structure.md).

New missions are added as reader plugins in `backend/src/orbis/readers/` (one module + tests
per mission).

User guide: [`docs/user-guide.md`](docs/user-guide.md). Project brief: `docs/brief.md`.

## Quick start

1. Download `Orbis-<version>.zip` from the
   [latest release](https://github.com/gaetanosettembre/Orbis-EO-Data-Explorer/releases/latest)
   and unzip it anywhere.
2. Double-click **`start.bat`** (Windows) or **`start.command`** (macOS).

The first time, if [uv](https://docs.astral.sh/uv/) is not installed, the launcher explains
what it is and asks before installing it (into your user folder, no administrator rights).
uv then downloads Python and Orbis's libraries; this takes a minute once. Orbis opens
<http://127.0.0.1:8000> in your browser. In **Sources**, add a folder or network share and
press **Scan**.

From a source checkout (`git clone`), the launchers also build the interface, which needs
[Node.js](https://nodejs.org) ≥ 20. The same from a terminal:

```bash
uv run python scripts/ensure_frontend.py   # build the UI if missing or out of date
uv run orbis serve --open                  # UI at http://127.0.0.1:8000, API docs at /api/docs
```

## Web interface

- **Explore**: scenes on a globe (or flat map) over Sentinel-2 cloudless imagery, or
  OpenStreetMap. Filter by mission, level, acquisition date, cloud cover, source and
  availability; search by product ID, date or folder name; jump to a city or to
  coordinates with **Go to place**. Zoomed out, each scene is a dot;
  zoomed in, its footprint. Click anywhere to list every scene covering that point; pick one
  for its metadata, a true-colour preview (optionally laid over the map) and the places it
  is stored, with *Copy path* and *Open folder*. A timeline above the results shows
  acquisitions per month; drag across it to set the date range. Links like
  `#/explore?scene=12` open a scene directly.
- **Sources**: add, edit, disable and remove folders, check that a NAS is reachable, start or
  cancel scans and follow their progress. Folders marked *Rescan automatically* are rescanned
  every 10 minutes (`[watch] interval_minutes` in `config.toml`; polling, because file-system
  events are unreliable on network shares).
- **Duplicates**: products stored in more than one place (for example both zipped and
  unzipped), with the space extra copies take. In folders where you allow it, choose the
  copy to keep and delete the others: to the Trash locally, permanently (after a separate
  confirmation) on network shares. Every deletion is re-checked and logged.
- **Errors**: files that could not be read during the last scans, and files no longer
  found, which you can forget from the index.
- **Info**: version, changelog, licence and credits, where the index and logs live, and a
  daily check for a newer release (`[updates] check = false` turns it off).

![A selected EnMAP scene: details and true-colour preview, laid over the map](docs/images/scene.jpg)

*EnMAP preview: contains modified EnMAP data © DLR 2022. Imagery: Sentinel-2 cloudless 2016 by EOX.*

The imagery comes from the internet (EOX and OpenStreetMap tile servers). Without a
connection Orbis draws a built-in Natural Earth outline map instead; the index, filters and
details are local and keep working.

> **No authentication.** By default Orbis listens on `127.0.0.1` only. Binding to `0.0.0.0`
> (`--host 0.0.0.0` or `[server] host` in `config.toml`) lets anyone on the network open it,
> see file paths, add sources and start scans. Scanned folders are never modified either way.
> *Open folder* only works in a browser on the server machine. See the user guide for LAN use
> and for starting Orbis at login on Windows (as your own user, not `SYSTEM`).

## Usage (CLI)

```bash
uv run orbis sources add PC "/Users/me/Data/PRISMA"     # macOS / local folder
uv run orbis sources add NAS \\NASCTO\share\PRISMA       # Windows (cmd/PowerShell): UNC, no drive letter
uv run orbis scan                    # incremental scan of all enabled sources
uv run orbis scan --source NAS       # one source only
uv run orbis scenes                  # list indexed scenes
uv run orbis duplicates              # scenes stored in more than one place
uv run orbis errors                  # per-file error log
uv run orbis sources list            # sources and reachability
uv run orbis serve [--host H] [--port P] [--open]
```

Scanning is **read-only**: nothing is ever written inside a source folder. Unchanged files
(same path, size, mtime) are skipped, so a re-scan takes well under a second. Removed files
are marked missing; an unreachable source (NAS offline) keeps its scenes in the index.
Compressed `.zip` products are extracted temporarily into Orbis's own cache directory and
deleted right after reading, which needs free space roughly the size of one product.

The index, cache and logs live in the per-user data directory (`%LOCALAPPDATA%\Orbis` on
Windows, `~/Library/Application Support/Orbis` on macOS). Override it with `--data-dir` or the
`ORBIS_DATA_DIR` environment variable. Settings and sources can also be declared in
`config.toml` in that directory (see the user guide).

## Development

Requirements: Python ≥ 3.11 and uv, Node.js ≥ 20 and npm; Windows or macOS.

```bash
# Backend
uv sync
uv run pytest
uv run ruff check && uv run ruff format --check

# Frontend
cd frontend
npm install
npm run lint
npm test           # unit tests (Vitest)
npm run build      # builds the UI into backend/src/orbis/static (served by `orbis serve`)
npm run dev        # dev server on http://localhost:5173 with hot reload, proxies /api to :8000
npx playwright install chromium   # once
npm run e2e        # browser tests on synthetic data (after npm run build; no network needed)
```

**Releasing**: bump `version` in `pyproject.toml` and `backend/src/orbis/__init__.py`, add a
section to `CHANGELOG.md`, then push a tag `v<version>`. The *Release* workflow builds the
interface, packages a zip without developer files, smoke-tests it and publishes it.

## API

The API is documented with OpenAPI at `/api/docs`. Main endpoints: `/api/sources` (CRUD),
`/api/scans` (start, `/status`, `/cancel`, `/runs`), `/api/scenes` (GeoJSON
FeatureCollection with filters `mission`, `level`, `date_from`, `date_to`, `cloud_min`,
`cloud_max`, `include_unknown_cloud`, `source`, `reachability`, `q`), `/api/scenes/at?lon=&lat=`,
`/api/scenes/timeline` (same filters, counts per month and level), `/api/scenes/{id}`,
`/api/scenes/{id}/quicklook`, `/api/duplicates`, `/api/errors`, `/api/facets`, `/api/health`.

## Repository layout

```text
backend/src/orbis/   Python package (API, indexer, mission readers, CLI)
backend/tests/       pytest suite (synthetic fixtures only, never real data)
frontend/            React + TypeScript + MapLibre (Vite); built into backend/src/orbis/static
frontend/e2e/        Playwright tests and the synthetic-data server they run against
scripts/             utilities: ensure_frontend.py (used by the launchers), inspect_he5.py,
                     build_offline_basemap.py
docs/                user guide, project brief and technical notes
start.bat            Windows launcher
start.command        macOS launcher
```

## Licence

Orbis is released under the [Apache License 2.0](LICENSE): you may use, modify and
redistribute it freely, also commercially, provided you keep the [`NOTICE`](NOTICE) file,
which credits the original author, Gaetano Settembre. See also
[`CONTRIBUTORS.md`](CONTRIBUTORS.md).

## Credits

- Imagery: [Sentinel-2 cloudless 2016](https://s2maps.eu) by EOX IT Services GmbH
  (contains modified Copernicus Sentinel data 2016), CC BY 4.0.
- Map: © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors.
- Offline outlines and place names: [Natural Earth](https://www.naturalearthdata.com),
  public domain.
- Screenshots: the EnMAP scene is DLR's public
  [example product](https://www.enmap.org/data_tools/exampledata/) (Tyrol, 12 June 2022):
  contains modified EnMAP data © DLR 2022. The PRISMA scenes are synthetic test files.

## Renaming the app

The display name lives in `backend/src/orbis/branding.py` and `frontend/src/branding.ts`.
