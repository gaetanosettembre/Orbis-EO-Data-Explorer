"""Build the offline basemap shipped with the frontend from Natural Earth data.

Natural Earth is public domain (https://www.naturalearthdata.com/about/terms-of-use/).
Download the two 1:50m GeoJSON files from
https://github.com/nvkelso/natural-earth-vector/tree/master/geojson
(``ne_50m_land.geojson`` and ``ne_50m_admin_0_boundary_lines_land.geojson``), then run:

    uv run python scripts/build_offline_basemap.py LAND.geojson BORDERS.geojson

Writes frontend/public/basemap/natural-earth-50m.geojson: one FeatureCollection whose
features carry ``kind`` = "land" or "border", simplified and rounded to keep it small.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from shapely.geometry import mapping, shape

OUT = Path(__file__).resolve().parent.parent / "frontend/public/basemap/natural-earth-50m.geojson"
TOLERANCE_DEG = 0.02  # ~2 km: invisible at the zooms where the basemap matters
DECIMALS = 2  # ~1 km


def _round(coords):
    if isinstance(coords[0], (int, float)):
        return [round(coords[0], DECIMALS), round(coords[1], DECIMALS)]
    return [_round(c) for c in coords]


def _features(path: Path, kind: str) -> list[dict]:
    out = []
    for f in json.loads(path.read_text(encoding="utf-8"))["features"]:
        geom = shape(f["geometry"]).simplify(TOLERANCE_DEG, preserve_topology=True)
        if geom.is_empty:
            continue
        g = mapping(geom)
        out.append(
            {
                "type": "Feature",
                "properties": {"kind": kind},
                "geometry": {"type": g["type"], "coordinates": _round(g["coordinates"])},
            }
        )
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("land", type=Path)
    ap.add_argument("borders", type=Path)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    fc = {
        "type": "FeatureCollection",
        "features": _features(args.land, "land") + _features(args.borders, "border"),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(fc, separators=(",", ":")), encoding="utf-8")
    print(f"{args.out}: {len(fc['features'])} features, {args.out.stat().st_size / 1024:.0f} KiB")


if __name__ == "__main__":
    main()
