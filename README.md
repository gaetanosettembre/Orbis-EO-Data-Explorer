# Orbis · EO Data Explorer

A local web app that answers one question: **which satellite images do I have, where are
they on Earth, and where are they stored?**

Orbis scans folders on local disks and network shares (including UNC paths such as
`\\NAS\share\...`), indexes the original satellite products it finds, and shows their
footprints on an interactive globe. It is **strictly read-only** on scanned folders: the
index and caches live in Orbis's own data directory.

Supported missions: **PRISMA** (`.he5`, loose or inside `.zip`). New missions are added as
reader plugins (see `docs/`).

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
