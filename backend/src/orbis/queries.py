"""Read-side queries over the index: scene search, point lookup, detail, facets.

Mission-agnostic. All filters are optional and combined with AND; multi-valued filters
(missions, levels, sources) match any of the given values.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from typing import Any

from shapely.geometry import Point, shape

Reachability = str  # "any" | "reachable" | "unreachable"


@dataclass(slots=True)
class SceneFilters:
    missions: list[str] = field(default_factory=list)
    levels: list[str] = field(default_factory=list)
    date_from: date | None = None  # inclusive, on acquisition start (UTC)
    date_to: date | None = None  # inclusive, on acquisition start (UTC)
    cloud_min: float | None = None
    cloud_max: float | None = None
    include_unknown_cloud: bool = True
    source_ids: list[int] = field(default_factory=list)
    reachability: Reachability = "any"
    q: str | None = None  # free text on product ID and file path


def _like(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _in(column: str, values: list[Any], params: list[Any]) -> str:
    params.extend(values)
    return f"{column} IN ({', '.join('?' * len(values))})"


def build_filters(f: SceneFilters) -> tuple[str, str, list[Any]]:
    """Return (WHERE clause, HAVING clause, params) for the scene summary query."""
    where: list[str] = []
    params: list[Any] = []
    if f.missions:
        where.append(_in("s.mission", f.missions, params))
    if f.levels:
        where.append(_in("s.product_level", [lv.upper() for lv in f.levels], params))
    if f.date_from is not None:
        where.append("s.datetime_start >= ?")
        params.append(f.date_from.isoformat())
    if f.date_to is not None:
        where.append("s.datetime_start < ?")
        params.append((f.date_to + timedelta(days=1)).isoformat())

    cloud: list[str] = []
    if f.cloud_min is not None:
        cloud.append("s.cloud_cover >= ?")
        params.append(f.cloud_min)
    if f.cloud_max is not None:
        cloud.append("s.cloud_cover <= ?")
        params.append(f.cloud_max)
    known = " AND ".join(["s.cloud_cover IS NOT NULL", *cloud])
    if f.include_unknown_cloud:
        where.append(f"(({known}) OR s.cloud_cover IS NULL)")
    else:
        where.append(f"({known})")

    if f.source_ids:
        params.extend(f.source_ids)
        where.append(
            "EXISTS (SELECT 1 FROM locations lf WHERE lf.scene_id = s.id AND lf.source_id IN "
            f"({', '.join('?' * len(f.source_ids))}))"
        )
    if f.q and f.q.strip():
        pattern = _like(f.q.strip())
        where.append(
            "(s.product_id LIKE ? ESCAPE '\\' OR EXISTS (SELECT 1 FROM locations lq"
            " WHERE lq.scene_id = s.id AND lq.rel_path LIKE ? ESCAPE '\\'))"
        )
        params.extend([pattern, pattern])

    having = ""
    if f.reachability == "reachable":
        having = "HAVING n_reachable > 0"
    elif f.reachability == "unreachable":
        having = "HAVING n_reachable = 0"
    return (" AND ".join(where) or "1"), having, params


_SUMMARY_SQL = """
SELECT s.id, s.product_id, s.mission, s.platform, s.product_level, s.processing,
       s.datetime_start, s.datetime_end, s.cloud_cover, s.geometry, s.geometry_source,
       s.bbox_west, s.bbox_south, s.bbox_east, s.bbox_north,
       COUNT(l.id) AS n_locations,
       SUM(CASE WHEN l.missing = 0 AND COALESCE(src.reachable, 1) = 1 THEN 1 ELSE 0 END)
           AS n_reachable,
       COUNT(DISTINCT l.container) AS n_containers,
       GROUP_CONCAT(DISTINCT src.name) AS source_names
FROM scenes s
JOIN locations l ON l.scene_id = s.id
JOIN sources src ON src.id = l.source_id
WHERE {where}
GROUP BY s.id
{having}
ORDER BY s.datetime_start DESC, s.product_id
"""


def _bbox(row: sqlite3.Row) -> list[float] | None:
    if row["bbox_west"] is None:
        return None
    return [row["bbox_west"], row["bbox_south"], row["bbox_east"], row["bbox_north"]]


def _feature(row: sqlite3.Row) -> dict[str, Any]:
    sources = sorted((row["source_names"] or "").split(",")) if row["source_names"] else []
    return {
        "type": "Feature",
        "id": row["id"],
        "geometry": json.loads(row["geometry"]) if row["geometry"] else None,
        "bbox": _bbox(row),
        "properties": {
            "id": row["id"],
            "product_id": row["product_id"],
            "mission": row["mission"],
            "platform": row["platform"],
            "product_level": row["product_level"],
            "processing": row["processing"],
            "datetime_start": row["datetime_start"],
            "datetime_end": row["datetime_end"],
            "cloud_cover": row["cloud_cover"],
            "geometry_source": row["geometry_source"],
            "n_locations": row["n_locations"],
            "n_reachable": row["n_reachable"],
            "reachable": row["n_reachable"] > 0,
            "duplicate": row["n_locations"] > 1,
            "mixed_containers": row["n_containers"] > 1,
            "sources": sources,
        },
    }


def search_scenes(conn: sqlite3.Connection, f: SceneFilters) -> list[dict[str, Any]]:
    """Scenes matching the filters, as GeoJSON Features (geometry may be null)."""
    where, having, params = build_filters(f)
    rows = conn.execute(_SUMMARY_SQL.format(where=where, having=having), params).fetchall()
    return [_feature(r) for r in rows]


def timeline(conn: sqlite3.Connection, f: SceneFilters) -> dict[str, Any]:
    """Scenes per acquisition month (UTC) and level, for every filter except the dates:
    the timeline is where the date range is chosen, so it must not shrink with it."""
    where, having, params = build_filters(replace(f, date_from=None, date_to=None))
    summary = _SUMMARY_SQL.format(where=where, having=having)
    rows = conn.execute(
        f"SELECT substr(datetime_start, 1, 7) AS month, product_level, COUNT(*) AS n"
        f" FROM ({summary}) GROUP BY 1, 2 ORDER BY 1",
        params,
    ).fetchall()
    months: dict[str, dict[str, int]] = {}
    undated = 0
    for r in rows:
        if r["month"] is None:
            undated += r["n"]
            continue
        months.setdefault(r["month"], {})[r["product_level"] or "unknown"] = r["n"]
    return {
        "months": [{"month": m, "counts": c} for m, c in months.items()],
        "undated": undated,
    }


def scenes_at_point(
    conn: sqlite3.Connection, lon: float, lat: float, f: SceneFilters | None = None
) -> list[dict[str, Any]]:
    """Scenes (matching the filters) whose footprint contains the point."""
    lon = ((lon + 180.0) % 360.0) - 180.0
    where, having, params = build_filters(f or SceneFilters())
    where += (
        " AND s.geometry IS NOT NULL AND s.bbox_south <= ? AND s.bbox_north >= ?"
        " AND ((s.bbox_west <= s.bbox_east AND ? BETWEEN s.bbox_west AND s.bbox_east)"
        " OR (s.bbox_west > s.bbox_east AND (? >= s.bbox_west OR ? <= s.bbox_east)))"
    )
    params += [lat, lat, lon, lon, lon]
    rows = conn.execute(_SUMMARY_SQL.format(where=where, having=having), params).fetchall()
    point = Point(lon, lat)
    return [_feature(r) for r in rows if shape(json.loads(r["geometry"])).intersects(point)]


def scene_detail(conn: sqlite3.Connection, scene_id: int) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM scenes WHERE id = ?", (scene_id,)).fetchone()
    if row is None:
        return None
    locations = [
        {
            "id": r["id"],
            "source_id": r["source_id"],
            "source": r["source"],
            "path": r["path"],
            "rel_path": r["rel_path"],
            "container": r["container"],
            "size": r["size"],
            "mtime": r["mtime"],
            "index_status": r["index_status"],
            "index_message": r["index_message"],
            "missing": bool(r["missing"]),
            "source_reachable": r["source_reachable"] is None or bool(r["source_reachable"]),
            "reachable": not r["missing"]
            and (r["source_reachable"] is None or bool(r["source_reachable"])),
            "first_seen_at": r["first_seen_at"],
            "last_seen_at": r["last_seen_at"],
        }
        for r in conn.execute(
            "SELECT l.*, src.name AS source, src.reachable AS source_reachable FROM locations l"
            " JOIN sources src ON src.id = l.source_id WHERE l.scene_id = ? ORDER BY l.path",
            (scene_id,),
        )
    ]
    return {
        "id": row["id"],
        "product_id": row["product_id"],
        "mission": row["mission"],
        "reader": row["reader"],
        "platform": row["platform"],
        "instrument": row["instrument"],
        "product_level": row["product_level"],
        "processing": row["processing"],
        "datetime_start": row["datetime_start"],
        "datetime_end": row["datetime_end"],
        "cloud_cover": row["cloud_cover"],
        "geometry_source": row["geometry_source"],
        "geometry": json.loads(row["geometry"]) if row["geometry"] else None,
        "bbox": _bbox(row),
        "properties": json.loads(row["properties"] or "{}"),
        "updated_at": row["updated_at"],
        "quicklook_url": f"/api/scenes/{row['id']}/quicklook" if row["quicklook"] else None,
        "quicklook_corners": json.loads(row["quicklook_corners"])
        if row["quicklook"] and row["quicklook_corners"]
        else None,
        "locations": locations,
        "duplicate": len(locations) > 1,
        "mixed_containers": len({loc["container"] for loc in locations}) > 1,
        "reachable": any(loc["reachable"] for loc in locations),
    }


def quicklook_file(conn: sqlite3.Connection, scene_id: int) -> str | None:
    row = conn.execute("SELECT quicklook FROM scenes WHERE id = ?", (scene_id,)).fetchone()
    return row["quicklook"] if row is not None and row["quicklook"] else None


def facets(conn: sqlite3.Connection) -> dict[str, Any]:
    """Values present in the index, to populate filter controls."""
    missions = [r[0] for r in conn.execute("SELECT DISTINCT mission FROM scenes ORDER BY 1")]
    levels = [
        {"mission": r[0], "level": r[1], "count": r[2]}
        for r in conn.execute(
            "SELECT mission, product_level, COUNT(*) FROM scenes"
            " WHERE product_level IS NOT NULL GROUP BY 1, 2 ORDER BY 1, 2"
        )
    ]
    span = conn.execute(
        "SELECT MIN(datetime_start), MAX(datetime_start), COUNT(*),"
        " SUM(cloud_cover IS NULL), SUM(geometry IS NULL) FROM scenes"
    ).fetchone()
    return {
        "missions": missions,
        "levels": levels,
        "date_min": span[0],
        "date_max": span[1],
        "total": span[2],
        "unknown_cloud": span[3] or 0,
        "no_geometry": span[4] or 0,
    }


def location_path(conn: sqlite3.Connection, location_id: int) -> str | None:
    row = conn.execute("SELECT path FROM locations WHERE id = ?", (location_id,)).fetchone()
    return row["path"] if row else None


def sources_with_stats(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT s.*,"
        " (SELECT COUNT(*) FROM locations l WHERE l.source_id = s.id) AS n_locations,"
        " (SELECT COUNT(*) FROM locations l WHERE l.source_id = s.id AND l.missing = 1)"
        "   AS n_missing,"
        " (SELECT COUNT(*) FROM scan_errors e WHERE e.source_id = s.id) AS n_errors,"
        " (SELECT COALESCE(SUM(l.size), 0) FROM locations l WHERE l.source_id = s.id"
        "   AND l.missing = 0) AS n_bytes"
        " FROM sources s ORDER BY s.name"
    ).fetchall()
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "root_path": r["root_path"],
            "enabled": bool(r["enabled"]),
            "watch": bool(r["watch"]),
            "origin": r["origin"],
            "reachable": None if r["reachable"] is None else bool(r["reachable"]),
            "last_scan_at": r["last_scan_at"],
            "n_locations": r["n_locations"],
            "n_missing": r["n_missing"],
            "n_errors": r["n_errors"],
            "n_bytes": r["n_bytes"],
            "allow_delete": bool(r["allow_delete"]),
        }
        for r in rows
    ]


def storage(conn: sqlite3.Connection) -> dict[str, Any]:
    """Space taken by the files found at the last scans, and what extra copies cost."""
    total = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(size), 0) FROM locations WHERE missing = 0"
    ).fetchone()
    by_level = conn.execute(
        "SELECT s.mission, s.product_level AS level, COUNT(*) AS files,"
        " COALESCE(SUM(l.size), 0) AS bytes"
        " FROM locations l JOIN scenes s ON s.id = l.scene_id WHERE l.missing = 0"
        " GROUP BY s.mission, s.product_level ORDER BY bytes DESC, s.mission, s.product_level"
    ).fetchall()
    dup = conn.execute(
        "SELECT COUNT(*) AS products, COALESCE(SUM(n - 1), 0) AS extra,"
        " COALESCE(SUM(total - biggest), 0) AS reclaimable FROM ("
        "  SELECT COUNT(*) AS n, SUM(size) AS total, MAX(size) AS biggest"
        "  FROM locations WHERE missing = 0 GROUP BY scene_id HAVING COUNT(*) > 1)"
    ).fetchone()
    return {
        "files": total[0],
        "bytes": total[1],
        "by_level": [dict(r) for r in by_level],
        "duplicates": {
            "products": dup["products"],
            "extra_copies": dup["extra"],
            "reclaimable_bytes": dup["reclaimable"],
        },
    }


def scan_errors(
    conn: sqlite3.Connection, source_id: int | None = None, limit: int = 200, offset: int = 0
) -> list[dict[str, Any]]:
    sql = (
        "SELECT e.*, s.name AS source FROM scan_errors e LEFT JOIN sources s ON s.id = e.source_id"
    )
    params: list[Any] = []
    if source_id is not None:
        sql += " WHERE e.source_id = ?"
        params.append(source_id)
    sql += " ORDER BY e.id DESC LIMIT ? OFFSET ?"
    params += [limit, offset]
    return [dict(r) for r in conn.execute(sql, params)]


def scan_runs(conn: sqlite3.Connection, limit: int = 20) -> list[dict[str, Any]]:
    return [
        dict(r)
        for r in conn.execute(
            "SELECT r.*, s.name AS source FROM scan_runs r LEFT JOIN sources s"
            " ON s.id = r.source_id ORDER BY r.id DESC LIMIT ?",
            (limit,),
        )
    ]
