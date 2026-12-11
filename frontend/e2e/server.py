"""Start Orbis on synthetic data for the end-to-end tests (never real products).

Usage (from the repository root):  uv run python frontend/e2e/server.py --port 8799

Builds a throwaway data folder with a few PRISMA-like files (made by the backend's test
fixtures), scans it, then serves the built UI and API until stopped.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "tests"))

from prisma_fixtures import prisma_name, write_prisma_he5, zip_file  # noqa: E402

from orbis.config import Settings  # noqa: E402
from orbis.db import connect  # noqa: E402
from orbis.scanner import Scanner  # noqa: E402
from orbis.store import add_source  # noqa: E402

# (level, start, stop, centre lon/lat, cloud %)
PRODUCTS = [
    ("L1", "20210107160309", "20210107160313", (-79.81, 21.83), 1.9),
    ("L2D", "20210107160309", "20210107160313", (-79.81, 21.83), 1.8),
    ("L2C", "20200311190810", "20200311190814", (-122.39, 38.82), 3.5),
    ("L2C", "20220615101500", "20220615101504", (10.9, 46.1), 12.0),
    ("L1", "20230902093000", "20230902093004", (14.25, 40.85), None),
]


def _iso(stamp: str) -> str:
    return f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}T{stamp[8:10]}:{stamp[10:12]}:{stamp[12:14]}.0"


def build(root: Path) -> Settings:
    data = root / "products"
    for level, start, stop, centre, cloud in PRODUCTS:
        write_prisma_he5(
            data / f"{prisma_name(level, start, stop)}.he5",
            level,
            center=centre,
            cloudy_pct=cloud,
            l1_cc_pct=cloud,
            start_iso=_iso(start),
            stop_iso=_iso(stop),
        )
    first = data / f"{prisma_name(*PRODUCTS[0][:3])}.he5"
    zip_file(first, data / "archive" / f"{first.stem}.zip")  # a duplicate, zipped

    settings = Settings(data_dir=root / "appdata", watch_interval_minutes=0)
    conn = connect(settings.db_path)
    source = add_source(conn, "Synthetic", str(data))
    Scanner(conn, cache_dir=settings.cache_dir, quicklook_dir=settings.quicklook_dir).scan_source(
        source
    )
    conn.close()
    return settings


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8799)
    args = parser.parse_args()

    import uvicorn

    from orbis.api.app import create_app

    root = Path(tempfile.mkdtemp(prefix="orbis-e2e-"))
    try:
        settings = build(root)
        app = create_app(settings)
        uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
