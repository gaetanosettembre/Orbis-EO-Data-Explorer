"""Persistence of sources, scenes and file locations (mission-agnostic)."""

from __future__ import annotations

import ctypes
import json
import logging
import os
import sqlite3
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePath
from typing import Any

from orbis.config import Settings
from orbis.db import utcnow
from orbis.models import FileLocation, GeometrySource, IndexStatus, SceneRecord

log = logging.getLogger(__name__)


class StoreError(ValueError):
    pass


class NotFoundError(StoreError):
    pass


# -- sources -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Source:
    id: int
    name: str
    root_path: str
    enabled: bool
    watch: bool
    origin: str
    reachable: bool | None
    last_scan_at: str | None
    allow_delete: bool = False

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Source:
        return cls(
            id=row["id"],
            name=row["name"],
            root_path=row["root_path"],
            enabled=bool(row["enabled"]),
            watch=bool(row["watch"]),
            origin=row["origin"],
            reachable=None if row["reachable"] is None else bool(row["reachable"]),
            last_scan_at=row["last_scan_at"],
            allow_delete=bool(row["allow_delete"]),
        )


def _validate_source(name: str, root_path: str) -> tuple[str, str]:
    name, root_path = name.strip(), root_path.strip()
    if not name:
        raise StoreError("source name must not be empty")
    if not root_path:
        raise StoreError("source path must not be empty")
    path = Path(root_path).expanduser()
    if not path.is_absolute() and not root_path.startswith(("\\\\", "//")):
        raise StoreError(f"source path must be absolute: {root_path}")
    return name, str(path)


#: WNetGetConnectionW results that still name the share: connected, or remembered but not
#: reconnected yet (a mapped drive Explorer has not opened since logon).
_WNET_NAMED = (0, 1201)  # NO_ERROR, ERROR_CONNECTION_UNAVAIL


def _mapped_drive_target(path: str) -> str:
    """On Windows, ``S:\\x`` -> ``\\\\server\\share\\x`` when S: is a mapped network drive.

    Only the session's table of drive mappings is read; the share itself is not contacted, so
    this is instant even when the NAS is offline. Elsewhere the path comes back unchanged.
    """
    if sys.platform != "win32":
        return path
    drive, rest = os.path.splitdrive(path)
    if len(drive) != 2 or drive[1] != ":":
        return path
    remote = ctypes.create_unicode_buffer(1024)
    size = ctypes.c_ulong(len(remote))
    result = ctypes.windll.mpr.WNetGetConnectionW(drive, remote, ctypes.byref(size))
    if result not in _WNET_NAMED or not remote.value:
        return path
    return remote.value.rstrip("\\") + rest


def _folder_key(root_path: str) -> tuple[str, ...]:
    """Path components for comparing source folders (drive mappings and case resolved)."""
    return PurePath(os.path.normcase(os.path.normpath(_mapped_drive_target(root_path)))).parts


def _check_no_overlap(
    conn: sqlite3.Connection, root_path: str, exclude_id: int | None = None
) -> None:
    """Refuse a folder that is, contains or lies inside another source's folder.

    Overlapping sources index the same files twice, and every product would then show up as
    a duplicate of itself. Mapped drives count as their share: S:\\ and \\\\NAS\\share overlap.
    """
    key = _folder_key(root_path)
    for other in list_sources(conn):
        if other.id == exclude_id:
            continue
        other_key = _folder_key(other.root_path)
        common = min(len(key), len(other_key))
        if key[:common] != other_key[:common]:
            continue
        if len(key) == len(other_key):
            relation = "is the same folder as"
        elif len(key) > len(other_key):
            relation = "is inside the folder of"
        else:
            relation = "contains the folder of"
        raise StoreError(
            f"{root_path} {relation} source {other.name!r} ({other.root_path}), so its "
            "products would be indexed twice. Change or remove that source instead."
        )


def add_source(
    conn: sqlite3.Connection,
    name: str,
    root_path: str,
    *,
    watch: bool = False,
    enabled: bool = True,
    origin: str = "user",
) -> Source:
    name, root_path = _validate_source(name, root_path)
    _check_no_overlap(conn, root_path)
    try:
        with conn:
            cur = conn.execute(
                "INSERT INTO sources (name, root_path, watch, enabled, origin, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (name, root_path, int(watch), int(enabled), origin, utcnow()),
            )
    except sqlite3.IntegrityError as exc:
        raise StoreError(f"a source named {name!r} already exists") from exc
    return get_source(conn, cur.lastrowid)  # type: ignore[arg-type]


def update_source(
    conn: sqlite3.Connection,
    source_id: int,
    *,
    name: str | None = None,
    root_path: str | None = None,
    watch: bool | None = None,
    enabled: bool | None = None,
    allow_delete: bool | None = None,
) -> Source:
    current = get_source(conn, source_id)
    new_name, new_path = _validate_source(name or current.name, root_path or current.root_path)
    if new_path != current.root_path:
        _check_no_overlap(conn, new_path, exclude_id=source_id)
    try:
        with conn:
            conn.execute(
                "UPDATE sources SET name = ?, root_path = ?, watch = ?, enabled = ?,"
                " allow_delete = ? WHERE id = ?",
                (
                    new_name,
                    new_path,
                    int(current.watch if watch is None else watch),
                    int(current.enabled if enabled is None else enabled),
                    int(current.allow_delete if allow_delete is None else allow_delete),
                    source_id,
                ),
            )
    except sqlite3.IntegrityError as exc:
        raise StoreError(f"a source named {new_name!r} already exists") from exc
    return get_source(conn, source_id)


def get_source(conn: sqlite3.Connection, source_id: int) -> Source:
    row = conn.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"no source with id {source_id}")
    return Source.from_row(row)


def get_source_by_name(conn: sqlite3.Connection, name: str) -> Source:
    row = conn.execute("SELECT * FROM sources WHERE name = ?", (name,)).fetchone()
    if row is None:
        raise NotFoundError(f"no source named {name!r}")
    return Source.from_row(row)


def list_sources(conn: sqlite3.Connection) -> list[Source]:
    return [Source.from_row(r) for r in conn.execute("SELECT * FROM sources ORDER BY name")]


def remove_source(conn: sqlite3.Connection, source_id: int) -> None:
    """Remove a source and its locations from the index (never touches files)."""
    get_source(conn, source_id)
    with conn:
        conn.execute("DELETE FROM sources WHERE id = ?", (source_id,))
        delete_orphan_scenes(conn)


def set_source_reachable(conn: sqlite3.Connection, source_id: int, reachable: bool) -> None:
    conn.execute(
        "UPDATE sources SET reachable = ?, last_checked_at = ? WHERE id = ?",
        (int(reachable), utcnow(), source_id),
    )


def sync_config_sources(conn: sqlite3.Connection, settings: Settings) -> None:
    """Upsert sources declared in config.toml (matched by name). Never deletes sources."""
    for cfg in settings.sources:
        row = conn.execute("SELECT id FROM sources WHERE name = ?", (cfg.name,)).fetchone()
        try:
            if row is None:
                add_source(
                    conn, cfg.name, cfg.path, watch=cfg.watch, enabled=cfg.enabled, origin="config"
                )
            else:
                update_source(
                    conn, row["id"], root_path=cfg.path, watch=cfg.watch, enabled=cfg.enabled
                )
        except StoreError as exc:  # e.g. overlapping folders: start anyway, say why
            log.error("config source skipped", extra={"source": cfg.name, "error": str(exc)})


# -- scenes and locations ------------------------------------------------------------------

_STATUS_RANK = {IndexStatus.ERROR: 0, IndexStatus.OK: 1}


def metadata_quality(record: SceneRecord, status: IndexStatus) -> int:
    """Higher is better: geometry quality first, then whether the light read succeeded."""
    return GeometrySource(record.geometry_source).rank * 2 + _STATUS_RANK[status]


def _iso(dt: Any) -> str | None:
    return dt.isoformat() if dt is not None else None


def upsert_scene(
    conn: sqlite3.Connection, record: SceneRecord, reader: str, status: IndexStatus
) -> int:
    """Insert or update a scene. Existing metadata is only replaced by equal or better."""
    quality = metadata_quality(record, status)
    now = utcnow()
    bbox = record.bbox or (None, None, None, None)
    values = (
        record.mission,
        reader,
        record.platform,
        record.instrument,
        record.product_level,
        record.processing,
        _iso(record.datetime_start),
        _iso(record.datetime_end),
        json.dumps(record.geometry) if record.geometry else None,
        str(record.geometry_source),
        *bbox,
        record.cloud_cover,
        json.dumps(record.properties, default=str, sort_keys=True),
        quality,
    )
    row = conn.execute(
        "SELECT id, quality FROM scenes WHERE product_id = ?", (record.product_id,)
    ).fetchone()
    if row is None:
        cur = conn.execute(
            "INSERT INTO scenes (mission, reader, platform, instrument, product_level, processing,"
            " datetime_start, datetime_end, geometry, geometry_source, bbox_west, bbox_south,"
            " bbox_east, bbox_north, cloud_cover, properties, quality, product_id, created_at,"
            " updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (*values, record.product_id, now, now),
        )
        return int(cur.lastrowid)  # type: ignore[arg-type]
    if quality >= row["quality"]:
        conn.execute(
            "UPDATE scenes SET mission = ?, reader = ?, platform = ?, instrument = ?,"
            " product_level = ?, processing = ?, datetime_start = ?, datetime_end = ?,"
            " geometry = ?, geometry_source = ?, bbox_west = ?, bbox_south = ?, bbox_east = ?,"
            " bbox_north = ?, cloud_cover = ?, properties = ?, quality = ?, updated_at = ?"
            " WHERE id = ?",
            (*values, now, row["id"]),
        )
    return int(row["id"])


def upsert_location(
    conn: sqlite3.Connection,
    scene_id: int,
    loc: FileLocation,
    status: IndexStatus,
    message: str | None = None,
) -> None:
    now = utcnow()
    conn.execute(
        "INSERT INTO locations (scene_id, source_id, path, rel_path, container, size, mtime,"
        " index_status, index_message, missing, first_seen_at, last_seen_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)"
        " ON CONFLICT (source_id, rel_path) DO UPDATE SET scene_id = excluded.scene_id,"
        " path = excluded.path, container = excluded.container, size = excluded.size,"
        " mtime = excluded.mtime, index_status = excluded.index_status,"
        " index_message = excluded.index_message, missing = 0,"
        " last_seen_at = excluded.last_seen_at",
        (
            scene_id,
            loc.source_id,
            loc.path,
            loc.rel_path,
            str(loc.container),
            loc.size,
            loc.mtime,
            str(status),
            message,
            now,
            now,
        ),
    )


def set_quicklook(
    conn: sqlite3.Connection,
    scene_id: int,
    file_name: str | None,
    corners: Sequence[tuple[float, float]] | None = None,
) -> None:
    """Record a scene's quicklook; ``None`` marks it as attempted without replacing one."""
    if file_name is None:
        conn.execute(
            "UPDATE scenes SET quicklook = '' WHERE id = ? AND quicklook IS NULL", (scene_id,)
        )
        return
    conn.execute(
        "UPDATE scenes SET quicklook = ?, quicklook_corners = ? WHERE id = ?",
        (file_name, json.dumps([list(c) for c in corners]) if corners else None, scene_id),
    )


def referenced_quicklooks(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT quicklook FROM scenes WHERE quicklook IS NOT NULL")}


def delete_orphan_scenes(conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        "DELETE FROM scenes WHERE NOT EXISTS (SELECT 1 FROM locations l WHERE l.scene_id = scenes.id)"
    )
    return cur.rowcount


def prune_quicklooks(conn: sqlite3.Connection, quicklook_dir: Path | None) -> int:
    """Delete preview PNGs (in Orbis's own data folder) that no scene refers to any more."""
    if quicklook_dir is None or not quicklook_dir.is_dir():
        return 0
    keep = referenced_quicklooks(conn)
    removed = 0
    for f in quicklook_dir.glob("*.png"):
        if f.name not in keep:
            f.unlink(missing_ok=True)
            removed += 1
    return removed


def missing_files(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Indexed files that the last scan of their (reachable) source did not find."""
    rows = conn.execute(
        "SELECT l.id, l.path, l.size, l.last_seen_at, l.scene_id, s.product_id,"
        " src.id AS source_id, src.name AS source,"
        " (SELECT COUNT(*) FROM locations o WHERE o.scene_id = l.scene_id AND o.id != l.id"
        "  AND o.missing = 0) AS other_copies"
        " FROM locations l JOIN scenes s ON s.id = l.scene_id"
        " JOIN sources src ON src.id = l.source_id"
        " WHERE l.missing = 1 ORDER BY src.name, l.path"
    ).fetchall()
    return [dict(r) for r in rows]


def forget_missing(conn: sqlite3.Connection, location_ids: Sequence[int] | None) -> tuple[int, int]:
    """Remove missing files from the index (all of them when location_ids is None).

    Only rows marked missing are touched, whatever ids are passed; a scene left without any
    file is removed too. Returns (files, scenes) removed. Nothing on disk is touched.
    """
    with conn:
        if location_ids is None:
            files = conn.execute("DELETE FROM locations WHERE missing = 1").rowcount
        else:
            ids = list(dict.fromkeys(int(i) for i in location_ids))
            files = 0
            for start in range(0, len(ids), 500):
                chunk = ids[start : start + 500]
                files += conn.execute(
                    f"DELETE FROM locations WHERE missing = 1 AND id IN ({', '.join('?' * len(chunk))})",
                    chunk,
                ).rowcount
        scenes = delete_orphan_scenes(conn)
    if files:
        log.info("missing files forgotten", extra={"files": files, "scenes": scenes})
    return files, scenes


# -- read helpers --------------------------------------------------------------------------


def duplicate_groups(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Scenes with more than one location, flagging mixed container types (e.g. .he5 + .zip)."""
    rows = conn.execute(
        "SELECT s.id AS scene_id, s.product_id, l.id AS location_id, l.path, l.container,"
        " l.size, l.missing, l.index_status, src.id AS source_id, src.name AS source,"
        " src.reachable, src.allow_delete FROM scenes s JOIN locations l ON l.scene_id = s.id"
        " JOIN sources src ON src.id = l.source_id"
        " WHERE s.id IN (SELECT scene_id FROM locations GROUP BY scene_id HAVING COUNT(*) > 1)"
        " ORDER BY s.product_id, l.path"
    ).fetchall()
    groups: dict[int, dict[str, Any]] = {}
    for r in rows:
        g = groups.setdefault(
            r["scene_id"],
            {"scene_id": r["scene_id"], "product_id": r["product_id"], "locations": []},
        )
        g["locations"].append(
            {
                "id": r["location_id"],
                "path": r["path"],
                "container": r["container"],
                "size": r["size"],
                "source_id": r["source_id"],
                "source": r["source"],
                "missing": bool(r["missing"]),
                "reachable": bool(r["reachable"]) and not r["missing"],
                "readable": r["index_status"] == "ok",
                "allow_delete": bool(r["allow_delete"]),
            }
        )
    for g in groups.values():
        g["mixed_containers"] = len({loc["container"] for loc in g["locations"]}) > 1
    return list(groups.values())
