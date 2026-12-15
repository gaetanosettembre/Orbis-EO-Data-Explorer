"""Build the place list behind the map's "Go to place" box from Natural Earth.

Natural Earth is public domain (https://www.naturalearthdata.com/about/terms-of-use/).
Download ``ne_10m_populated_places.geojson`` from
https://github.com/nvkelso/natural-earth-vector/tree/master/geojson, then run:

    uv run python scripts/build_places.py ne_10m_populated_places.geojson

Writes frontend/public/places/natural-earth-places.json: one row per place,
``[name, country, region, lon, lat, population, alternatives]``, largest first.
``alternatives`` joins (with "|") other Latin-script names such as the Italian, English,
German, French, Spanish and Portuguese ones, so "Torino" finds Turin.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "frontend/public/places/natural-earth-places.json"
ALT_FIELDS = ("NAMEASCII", "NAME_EN", "NAME_IT", "NAME_DE", "NAME_FR", "NAME_ES", "NAME_PT")


def _latin(text: str) -> bool:
    """True for names written in Latin script (Basic Latin to Latin Extended Additional)."""
    return all(ord(ch) < 0x0250 or 0x1E00 <= ord(ch) <= 0x1EFF for ch in text)


def build(features: list[dict]) -> list[list]:
    rows = []
    for f in features:
        p = f["properties"]
        name = (p.get("NAME") or "").strip()
        if not name:
            continue
        alts: list[str] = []
        for field in ALT_FIELDS:
            v = (p.get(field) or "").strip()
            if v and v != name and v not in alts and _latin(v):
                alts.append(v)
        for v in (p.get("NAMEALT") or "").split("|"):
            v = v.strip()
            if v and v != name and v not in alts and _latin(v):
                alts.append(v)
        rows.append(
            [
                name,
                (p.get("ADM0NAME") or "").strip(),
                (p.get("ADM1NAME") or "").strip(),
                round(float(p["LONGITUDE"]), 3),
                round(float(p["LATITUDE"]), 3),
                int(p.get("POP_MAX") or 0),
                "|".join(alts),
            ]
        )
    rows.sort(key=lambda r: (-r[5], r[0]))
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("places", type=Path)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    data = json.loads(args.places.read_text(encoding="utf-8"))
    rows = build(data["features"])
    payload = {
        "source": "Natural Earth 1:10m populated places (public domain)",
        "fields": ["name", "country", "region", "lon", "lat", "population", "alternatives"],
        "places": rows,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    print(f"{len(rows)} places -> {args.out} ({args.out.stat().st_size / 1024:.0f} KiB)")


if __name__ == "__main__":
    main()
