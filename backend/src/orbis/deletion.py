"""Deleting duplicate copies of a product: the only write Orbis ever makes in a data folder.

The rule (docs/brief.md, data-safety exception): a copy may be deleted only when the user
asks for it, in a source where deleting was switched on, from the machine Orbis runs on, never
the last copy, and only after checking *right before deleting* that

- the copy being kept exists, is a regular file, still has the size and modification time
  the index recorded, was read successfully and is not the same file as the one deleted;
- the file being deleted is a single product file (``.he5`` or ``.zip``, never a folder),
  lies inside its source folder, is not a link, and still has the indexed size and time.

Local files go to the Trash / Recycle Bin. On network shares there is no Trash, so deleting
is permanent and needs its own confirmation. Every deletion is logged in the index
(``deletions``) and in the log file.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import stat
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from orbis.db import utcnow
from orbis.store import _mapped_drive_target

log = logging.getLogger(__name__)

DELETABLE_CONTAINERS = ("he5", "zip")
NETWORK_FS = {"smbfs", "afpfs", "nfs", "nfs4", "webdav", "cifs", "smb3", "fuse.sshfs", "davfs"}
RECYCLE_FOLDERS = ("@Recycle", "#recycle", "#Recycle", "$RECYCLE.BIN", ".recycle")
MTIME_TOLERANCE = 1e-3  # seconds; float round trips through SQLite are exact, FS are not


class DeletionRefused(Exception):
    """A request that must not be carried out; the message says why, for the user."""


@dataclass(frozen=True, slots=True)
class _Loc:
    id: int
    scene_id: int
    product_id: str
    source_id: int
    source_name: str
    root_path: str
    allow_delete: bool
    path: str
    container: str
    size: int
    mtime: float
    status: str
    missing: bool


@dataclass(slots=True)
class PlanItem:
    location_id: int
    path: str
    source_id: int
    source: str
    size: int
    method: str  # 'trash' | 'permanent'
    recycle_folder: str | None  # a network recycle bin found on the share, if any


@dataclass(slots=True)
class Plan:
    scene_id: int
    product_id: str
    kept_path: str
    items: list[PlanItem]

    @property
    def needs_permanent_confirmation(self) -> bool:
        return any(i.method == "permanent" for i in self.items)

    def as_dict(self) -> dict[str, Any]:
        return {
            "scene_id": self.scene_id,
            "product_id": self.product_id,
            "kept_path": self.kept_path,
            "items": [asdict(i) for i in self.items],
            "bytes": sum(i.size for i in self.items),
            "needs_permanent_confirmation": self.needs_permanent_confirmation,
        }


# -- where a file lives --------------------------------------------------------------------


@lru_cache(maxsize=1)
def _posix_mounts() -> tuple[tuple[str, str], ...]:
    """(mount point, file-system type), longest mount point first."""
    mounts: list[tuple[str, str]] = []
    try:
        if sys.platform == "darwin":
            out = subprocess.run(
                ["/sbin/mount"], capture_output=True, text=True, timeout=5, check=False
            ).stdout
            for line in out.splitlines():  # "//u@nas/share on /Volumes/share (smbfs, ...)"
                if " on " in line and "(" in line:
                    point = line.split(" on ", 1)[1].rsplit(" (", 1)[0]
                    fstype = line.rsplit(" (", 1)[1].split(",")[0].strip(") ")
                    mounts.append((point, fstype))
        else:
            for line in Path("/proc/mounts").read_text().splitlines():
                parts = line.split()
                if len(parts) >= 3:
                    mounts.append((parts[1].replace("\\040", " "), parts[2]))
    except (OSError, subprocess.SubprocessError):
        return ()
    return tuple(sorted(mounts, key=lambda m: len(m[0]), reverse=True))


def is_network_path(path: str) -> bool:
    """True when the file is on a network share (no Trash there)."""
    if sys.platform == "win32":
        target = _mapped_drive_target(path)
        if target.startswith(("\\\\", "//")):
            return True
        drive = os.path.splitdrive(target)[0]
        if drive:
            import ctypes

            return ctypes.windll.kernel32.GetDriveTypeW(drive + "\\") == 4  # DRIVE_REMOTE
        return False
    _posix_mounts.cache_clear()  # shares come and go; the mount table is cheap to read
    real = os.path.realpath(path)
    for point, fstype in _posix_mounts():
        if real == point or real.startswith(point.rstrip("/") + "/"):
            return fstype.lower() in NETWORK_FS
    return False


def find_recycle_folder(path: str, levels: int = 8) -> str | None:
    """A NAS recycle-bin folder above the file (QNAP @Recycle, Synology #recycle...)."""
    folder = Path(path).parent
    for _ in range(levels):
        for name in RECYCLE_FOLDERS:
            candidate = folder / name
            try:
                if candidate.is_dir():
                    return str(candidate)
            except OSError:
                pass
        if folder.parent == folder:
            break
        folder = folder.parent
    return None


# -- checks --------------------------------------------------------------------------------


def _load(conn: sqlite3.Connection, location_id: int) -> _Loc:
    row = conn.execute(
        "SELECT l.id, l.scene_id, s.product_id, l.source_id, src.name AS source_name,"
        " src.root_path, src.allow_delete, l.path, l.container, l.size, l.mtime,"
        " l.index_status, l.missing FROM locations l JOIN scenes s ON s.id = l.scene_id"
        " JOIN sources src ON src.id = l.source_id WHERE l.id = ?",
        (location_id,),
    ).fetchone()
    if row is None:
        raise DeletionRefused(f"File {location_id} is not in the index (rescan and try again).")
    return _Loc(
        id=row["id"],
        scene_id=row["scene_id"],
        product_id=row["product_id"],
        source_id=row["source_id"],
        source_name=row["source_name"],
        root_path=row["root_path"],
        allow_delete=bool(row["allow_delete"]),
        path=row["path"],
        container=row["container"],
        size=row["size"],
        mtime=row["mtime"],
        status=row["index_status"],
        missing=bool(row["missing"]),
    )


def _unchanged(loc: _Loc, what: str) -> os.stat_result:
    """The file exists, is a regular file (not a link) and matches the index."""
    try:
        st = os.lstat(loc.path)
    except OSError as exc:
        raise DeletionRefused(f"{what} cannot be reached: {loc.path} ({exc.strerror}).") from exc
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        raise DeletionRefused(f"{what} is not a regular file: {loc.path}.")
    if st.st_size != loc.size or abs(st.st_mtime - loc.mtime) > MTIME_TOLERANCE:
        raise DeletionRefused(
            f"{what} changed since the last scan: {loc.path}. Rescan the folder and try again."
        )
    return st


def _inside(path: str, root: str) -> bool:
    try:
        Path(os.path.realpath(path)).relative_to(os.path.realpath(root))
    except ValueError:
        return False
    return True


def _check_keep(keep: _Loc) -> os.stat_result:
    if keep.missing:
        raise DeletionRefused(f"The copy to keep was not found at the last scan: {keep.path}.")
    if keep.status != "ok":
        raise DeletionRefused(
            f"The copy to keep could not be read when it was indexed: {keep.path}. "
            "Keep a copy that reads correctly."
        )
    st = _unchanged(keep, "The copy to keep")
    try:
        with Path(keep.path).open("rb") as f:  # readable now, not only listed
            f.read(4096)
    except OSError as exc:
        raise DeletionRefused(f"The copy to keep cannot be read: {keep.path}.") from exc
    return st


def _check_delete(loc: _Loc, keep: _Loc, keep_stat: os.stat_result) -> PlanItem:
    if loc.scene_id != keep.scene_id:
        raise DeletionRefused("Every copy to delete must be of the same product as the one kept.")
    if not loc.allow_delete:
        raise DeletionRefused(
            f"Deleting is not allowed in “{loc.source_name}”. Switch it on in Sources first."
        )
    if loc.container not in DELETABLE_CONTAINERS:
        raise DeletionRefused(
            f"Only single product files (.he5, .zip) can be deleted, not folders: {loc.path}."
        )
    if loc.missing:
        raise DeletionRefused(f"This copy was not found at the last scan: {loc.path}.")
    if not _inside(loc.path, loc.root_path):
        raise DeletionRefused(f"The file is outside its source folder: {loc.path}.")
    st = _unchanged(loc, "The copy to delete")
    if (st.st_dev, st.st_ino) == (keep_stat.st_dev, keep_stat.st_ino) and st.st_ino:
        raise DeletionRefused(
            f"{loc.path} and the copy to keep are the same file seen through two paths."
        )
    network = is_network_path(loc.path)
    return PlanItem(
        location_id=loc.id,
        path=loc.path,
        source_id=loc.source_id,
        source=loc.source_name,
        size=loc.size,
        method="permanent" if network else "trash",
        recycle_folder=find_recycle_folder(loc.path) if network else None,
    )


def plan(conn: sqlite3.Connection, keep_id: int, delete_ids: Sequence[int]) -> Plan:
    """Check a request without changing anything; raises DeletionRefused with the reason."""
    ids = list(dict.fromkeys(delete_ids))
    if not ids:
        raise DeletionRefused("Choose at least one copy to delete.")
    if keep_id in ids:
        raise DeletionRefused("The copy to keep cannot also be deleted.")
    keep = _load(conn, keep_id)
    keep_stat = _check_keep(keep)
    items = [_check_delete(_load(conn, i), keep, keep_stat) for i in ids]
    return Plan(keep.scene_id, keep.product_id, keep.path, items)


# -- deleting ------------------------------------------------------------------------------


def _to_trash(path: str) -> None:
    from send2trash import send2trash

    send2trash(path)


def execute(
    conn: sqlite3.Connection,
    keep_id: int,
    delete_ids: Sequence[int],
    *,
    confirm_permanent: bool,
    trash: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Delete the chosen copies, re-checking every condition right before each file."""
    first = plan(conn, keep_id, delete_ids)
    if first.needs_permanent_confirmation and not confirm_permanent:
        raise DeletionRefused(
            "Some copies are on a network share, where there is no Trash: deleting them is "
            "permanent. Confirm permanent deletion to go ahead."
        )
    results: list[dict[str, Any]] = []
    for item in first.items:
        try:
            keep = _load(conn, keep_id)
            keep_stat = _check_keep(keep)  # still there, a moment later
            checked = _check_delete(_load(conn, item.location_id), keep, keep_stat)
            if checked.method == "permanent" and not confirm_permanent:
                raise DeletionRefused("Permanent deletion was not confirmed.")
            if checked.method == "trash":
                (trash or _to_trash)(checked.path)
            else:
                Path(checked.path).unlink()
        except DeletionRefused as exc:
            results.append({"location_id": item.location_id, "path": item.path, "error": str(exc)})
            continue
        except OSError as exc:
            msg = f"Could not delete {item.path}: {exc.strerror or exc}. Nothing was changed."
            log.warning("delete failed", extra={"path": item.path, "error": str(exc)})
            results.append({"location_id": item.location_id, "path": item.path, "error": msg})
            continue
        with conn:
            conn.execute("DELETE FROM locations WHERE id = ?", (item.location_id,))
            conn.execute(
                "INSERT INTO deletions (deleted_at, source_id, source_name, product_id, path,"
                " size, method, kept_path) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    utcnow(),
                    item.source_id,
                    item.source,
                    first.product_id,
                    item.path,
                    item.size,
                    checked.method,
                    first.kept_path,
                ),
            )
        log.warning(
            "duplicate deleted",
            extra={"path": item.path, "method": checked.method, "kept": first.kept_path},
        )
        results.append(
            {"location_id": item.location_id, "path": item.path, "method": checked.method}
        )
    return {
        "product_id": first.product_id,
        "kept_path": first.kept_path,
        "results": results,
        "deleted": sum(1 for r in results if "method" in r),
        "bytes": sum(i.size for i, r in zip(first.items, results, strict=True) if "method" in r),
    }


def recent_deletions(conn: sqlite3.Connection, limit: int = 50) -> list[dict[str, Any]]:
    return [
        dict(r) for r in conn.execute("SELECT * FROM deletions ORDER BY id DESC LIMIT ?", (limit,))
    ]
