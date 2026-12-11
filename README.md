# Orbis · EO Data Explorer

A local web app that answers one question: **which satellite images do I have, where are
they on Earth, and where are they stored?**

Orbis scans folders on local disks and network shares (including UNC paths such as
`\\NAS\share\...`), indexes the original satellite products it finds, and shows their
footprints on an interactive globe. It is **strictly read-only** on scanned folders: the
index and caches live in Orbis's own data directory.

Supported missions: **PRISMA** (`.he5`, loose or inside `.zip`). New missions are added as
reader plugins in `backend/src/orbis/readers/` (one module + tests per mission).

> Status: under development. See `docs/brief.md` for the full project brief.

## Requirements

- Python ≥ 3.11 and [uv](https://docs.astral.sh/uv/)
- Node.js ≥ 20 and npm (only to build the frontend)
- Windows or macOS

## Setup (development)

```bash
# Backend
uv sync
uv run pytest
uv run ruff check && uv run ruff format --check

# Frontend
cd frontend
npm install
npm run lint
npm run build      # outputs frontend/dist
npm run dev        # dev server on http://localhost:5173, proxies /api to :8000
```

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
```

Scanning is **read-only**: nothing is ever written inside a source folder. Unchanged files
(same path, size, mtime) are skipped, so a re-scan takes well under a second. Removed files
are marked missing; an unreachable source (NAS offline) keeps its scenes in the index.
Compressed `.zip` products are extracted temporarily into Orbis's own cache directory and
deleted right after reading, which needs free space roughly the size of one product.

The index lives in the per-user data directory (`%LOCALAPPDATA%\\Orbis` on Windows,
`~/Library/Application Support/Orbis` on macOS). Override it with `--data-dir` or the
`ORBIS_DATA_DIR` environment variable. Sources can also be declared in `config.toml` in that
directory (see `backend/src/orbis/config.py`).

## Web server and API

```bash
uv run orbis serve                   # http://127.0.0.1:8000, API docs at /api/docs
uv run orbis serve --host 0.0.0.0    # expose on the LAN (see warning below)
```

The API is documented with OpenAPI at `/api/docs`. Main endpoints: `/api/sources` (CRUD),
`/api/scans` (start, `/status`, `/cancel`, `/runs`), `/api/scenes` (GeoJSON
FeatureCollection with filters `mission`, `level`, `date_from`, `date_to`, `cloud_min`,
`cloud_max`, `include_unknown_cloud`, `source`, `reachability`, `q`), `/api/scenes/at?lon=&lat=`,
`/api/scenes/{id}`, `/api/duplicates`, `/api/errors`, `/api/facets`, `/api/health`.

> **No authentication.** By default Orbis listens on `127.0.0.1` only. Binding to `0.0.0.0`
> (`--host` or `[server] host` in `config.toml`) lets anyone on the network open it, see file
> paths, add sources and start scans. Scanned folders are never modified either way.
> "Open containing folder" only works for a browser running on the server machine.

## Repository layout

```text
backend/src/orbis/   Python package (API, indexer, mission readers, CLI)
backend/tests/       pytest suite (synthetic fixtures only, never real data)
frontend/            React + TypeScript + MapLibre (Vite)
scripts/             developer utilities (e.g. inspect_he5.py)
docs/                project brief and technical notes
```

## Renaming the app

The display name lives in `backend/src/orbis/branding.py` and `frontend/src/branding.ts`.
