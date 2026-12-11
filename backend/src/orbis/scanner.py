"""Incremental, read-only scanner of source folders (mission-agnostic).

For each source: walk the tree, hand candidate files to the matching reader, and update
the index. Files whose (relative path, size, mtime) did not change are skipped. Files no
longer found are marked missing, except under folders that could not be listed. A source
whose root is unreachable keeps its index entries untouched.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
import time
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath

from orbis import quicklook
from orbis.db import utcnow
from orbis.models import ContainerType, FileLocation, FilenameInfo, IndexStatus, SceneRecord
from orbis.readers import ReadContext, ReaderError, get_reader, reader_for, reader_for_zip
from orbis.readers.base import MissionReader
from orbis.store import (
    Source,
    get_source,
    list_sources,
    referenced_quicklooks,
    set_quicklook,
    set_source_reachable,
    upsert_location,
    upsert_scene,
)

log = logging.getLogger(__name__)

# Folder names never descended into (NAS/OS housekeeping folders).
EXCLUDED_DIRS = frozenset(
    {"@eaDir", "#recycle", "#snapshot", "$RECYCLE.BIN", "System Volume Information", "__MACOSX"}
)
COMMIT_EVERY = 25


@dataclass
class ScanProgress:
    source_id: int
    source_name: str
    scan_run_id: int | None = None
    status: str = "running"  # running | done | unreachable | failed | cancelled
    files_seen: int = 0
    candidates: int = 0
    indexed: int = 0
    skipped: int = 0
    missing: int = 0
    errors: int = 0
    current_path: str | None = None
    message: str | None = None
    started_at: str = field(default_factory=utcnow)
    finished_at: str | None = None

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


ProgressCallback = Callable[[ScanProgress], None]


@dataclass(frozen=True, slots=True)
class _Candidate:
    path: Path
    rel_path: str
    size: int
    mtime: float
    reader: MissionReader


def _container_of(path: Path) -> ContainerType:
    suffix = path.suffix.lower()
    if suffix == ".zip":
        return ContainerType.ZIP
    if suffix in (".he5", ".h5", ".hdf5"):
        return ContainerType.HE5
    return ContainerType.FOLDER  # e.g. the metadata file of an unpacked product


def _root_is_reachable(root: Path) -> bool:
    try:
        return root.is_dir()
    except OSError:
        return False


class Scanner:
    def __init__(
        self,
        conn: sqlite3.Connection,
        cache_dir: Path | None = None,
        on_progress: ProgressCallback | None = None,
        cancel: threading.Event | None = None,
        quicklook_dir: Path | None = None,
    ) -> None:
        self.conn = conn
        #: Where quicklook PNGs go; None turns quicklooks off.
        self.quicklook_dir = quicklook_dir
        self.ctx = ReadContext(cache_dir=cache_dir, quicklook=quicklook_dir is not None)
        self._zip_sniffs: dict[str, tuple[int, float, str | None]] = {}
        self.on_progress = on_progress
        self.cancel = cancel or threading.Event()

    # -- public API ---------------------------------------------------------------------

    def scan_all(self) -> list[ScanProgress]:
        return [self.scan_source(s) for s in list_sources(self.conn) if s.enabled]

    def scan_source(self, source: Source | int) -> ScanProgress:
        if isinstance(source, int):
            source = get_source(self.conn, source)
        progress = ScanProgress(source_id=source.id, source_name=source.name)
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO scan_runs (source_id, started_at, status) VALUES (?, ?, 'running')",
                (source.id, progress.started_at),
            )
        progress.scan_run_id = cur.lastrowid
        self._emit(progress)

        root = Path(source.root_path)
        try:
            if not _root_is_reachable(root):
                progress.status = "unreachable"
                progress.message = f"source root not reachable: {source.root_path}"
                log.warning(
                    "source not reachable", extra={"source": source.name, "root": str(root)}
                )
                with self.conn:
                    set_source_reachable(self.conn, source.id, False)
            else:
                with self.conn:
                    set_source_reachable(self.conn, source.id, True)
                self._scan_reachable(source, root, progress)
        except Exception as exc:  # never let a scan die silently
            log.exception("scan failed", extra={"source": source.name})
            progress.status = "failed"
            progress.message = f"{type(exc).__name__}: {exc}"
            self.conn.rollback()
        finally:
            progress.finished_at = utcnow()
            progress.current_path = None
            self._finish_run(progress)
            self._emit(progress)
        return progress

    # -- internals ----------------------------------------------------------------------

    def _scan_reachable(self, source: Source, root: Path, progress: ScanProgress) -> None:
        known = {
            r["rel_path"]: (r["id"], r["size"], r["mtime"], r["index_status"], r["scene_id"])
            for r in self.conn.execute(
                "SELECT id, rel_path, size, mtime, index_status, scene_id FROM locations"
                " WHERE source_id = ?",
                (source.id,),
            )
        }
        # Scenes indexed before quicklooks existed: their unchanged files are read once more.
        needs_quicklook: set[int] = set()
        if self.quicklook_dir is not None:
            needs_quicklook = {
                r[0] for r in self.conn.execute("SELECT id FROM scenes WHERE quicklook IS NULL")
            }
        self._zip_sniffs = {
            r["rel_path"]: (r["size"], r["mtime"], r["reader"])
            for r in self.conn.execute(
                "SELECT rel_path, size, mtime, reader FROM zip_sniffs WHERE source_id = ?",
                (source.id,),
            )
        }
        seen_unchanged: list[int] = []
        seen_paths: set[str] = set()
        failed_dirs: list[str] = []
        pending = 0
        last_emit = 0.0

        for cand in self._walk(root, source, progress, failed_dirs):
            if self.cancel.is_set():
                progress.status = "cancelled"
                break
            seen_paths.add(cand.rel_path)
            prev = known.get(cand.rel_path)
            unchanged = prev is not None and prev[1] == cand.size and prev[2] == cand.mtime
            backfill = (
                unchanged
                and prev[4] in needs_quicklook
                and prev[3] == IndexStatus.OK
                and cand.reader.provides_quicklook
            )
            if unchanged and not backfill:
                seen_unchanged.append(prev[0])
                progress.skipped += 1
            else:
                progress.current_path = str(cand.path)
                self._emit(progress)
                scene_id = self._index_file(source, cand, progress)
                needs_quicklook.discard(scene_id)
                pending += 1
                if pending >= COMMIT_EVERY:
                    self.conn.commit()
                    pending = 0
            now = time.monotonic()
            if now - last_emit > 0.5:
                self._emit(progress)
                last_emit = now

        now_iso = utcnow()
        self.conn.executemany(
            "UPDATE locations SET last_seen_at = ?, missing = 0 WHERE id = ?",
            [(now_iso, loc_id) for loc_id in seen_unchanged],
        )
        if progress.status != "cancelled":
            gone = [
                loc_id
                for rel, (loc_id, *_rest) in known.items()
                if rel not in seen_paths and not _under_any(rel, failed_dirs)
            ]
            newly_missing = 0
            for loc_id in gone:
                cur = self.conn.execute(
                    "UPDATE locations SET missing = 1 WHERE id = ? AND missing = 0", (loc_id,)
                )
                newly_missing += cur.rowcount
            progress.missing = len(gone)
            if newly_missing:
                log.info(
                    "files marked missing", extra={"source": source.name, "count": newly_missing}
                )
            self.conn.execute(
                "UPDATE sources SET last_scan_at = ? WHERE id = ?", (now_iso, source.id)
            )
            progress.status = "done"
        self.conn.commit()
        self._prune_quicklooks()

    def _prune_quicklooks(self) -> None:
        """Delete quicklook files no scene refers to any more (e.g. after a removed source)."""
        if self.quicklook_dir is None or not self.quicklook_dir.is_dir():
            return
        keep = referenced_quicklooks(self.conn)
        for f in self.quicklook_dir.glob("*.png"):
            if f.name not in keep:
                f.unlink(missing_ok=True)

    def _walk(
        self, root: Path, source: Source, progress: ScanProgress, failed_dirs: list[str]
    ) -> Iterator[_Candidate]:
        stack: list[tuple[Path, PurePosixPath]] = [(root, PurePosixPath())]
        while stack:
            directory, rel_dir = stack.pop()
            try:
                with os.scandir(directory) as it:
                    entries = sorted(it, key=lambda e: e.name)
            except OSError as exc:
                failed_dirs.append(rel_dir.as_posix())
                self._record_error(source, progress, str(directory), "walk", str(exc))
                continue
            subdirs: list[tuple[Path, PurePosixPath]] = []
            for entry in entries:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if entry.name.startswith(".") or entry.name in EXCLUDED_DIRS:
                            continue
                        subdirs.append((Path(entry.path), rel_dir / entry.name))
                        continue
                    if not entry.is_file():
                        continue
                    progress.files_seen += 1
                    reader = reader_for(Path(entry.name))
                    st = None
                    if reader is None and entry.name.lower().endswith(".zip"):
                        st = entry.stat()
                        rel = (rel_dir / entry.name).as_posix()
                        reader = self._sniff_zip(source, Path(entry.path), rel, st)
                    if reader is None:
                        continue
                    st = st or entry.stat()
                except OSError as exc:
                    # Unknown state: protect any indexed copy here from being marked missing.
                    failed_dirs.append((rel_dir / entry.name).as_posix())
                    self._record_error(source, progress, entry.path, "walk", str(exc))
                    continue
                progress.candidates += 1
                yield _Candidate(
                    path=Path(entry.path),
                    rel_path=(rel_dir / entry.name).as_posix(),
                    size=st.st_size,
                    mtime=st.st_mtime,
                    reader=reader,
                )
            stack.extend(reversed(subdirs))

    def _sniff_zip(
        self, source: Source, path: Path, rel_path: str, st: os.stat_result
    ) -> MissionReader | None:
        """Recognise a zip with an unknown name from its member list (cached per file)."""
        cached = self._zip_sniffs.get(rel_path)
        if cached is not None and cached[0] == st.st_size and cached[1] == st.st_mtime:
            return get_reader(cached[2]) if cached[2] else None
        try:
            with zipfile.ZipFile(path) as zf:
                reader = reader_for_zip(zf.namelist())
        except (OSError, zipfile.BadZipFile, ValueError) as exc:
            log.debug("not a readable zip", extra={"path": str(path), "error": str(exc)})
            reader = None
        name = reader.name if reader else None
        self.conn.execute(
            "INSERT INTO zip_sniffs (source_id, rel_path, size, mtime, reader) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT (source_id, rel_path) DO UPDATE SET size = excluded.size,"
            " mtime = excluded.mtime, reader = excluded.reader",
            (source.id, rel_path, st.st_size, st.st_mtime, name),
        )
        self._zip_sniffs[rel_path] = (st.st_size, st.st_mtime, name)
        return reader

    def _fallback_record(self, reader: MissionReader, path: Path) -> SceneRecord:
        """What the file name tells, or at least a placeholder, when reading failed."""
        try:
            return SceneRecord.from_filename(reader.parse_filename(path))
        except ValueError:
            return SceneRecord.from_filename(
                FilenameInfo(product_id=path.stem.upper(), mission=reader.mission)
            )

    def _index_file(self, source: Source, cand: _Candidate, progress: ScanProgress) -> int:
        reader = cand.reader
        status = IndexStatus.OK
        message: str | None = None
        started = time.perf_counter()
        try:
            record = reader.read_metadata(cand.path, self.ctx)
        except ReaderError as exc:
            status, message = IndexStatus.ERROR, str(exc)
            record = self._fallback_record(reader, cand.path)
            self._record_error(source, progress, str(cand.path), "read", message)
        except Exception as exc:  # a reader bug must not stop the scan
            status, message = IndexStatus.ERROR, f"{type(exc).__name__}: {exc}"
            log.exception("reader crashed", extra={"path": str(cand.path), "reader": reader.name})
            record = self._fallback_record(reader, cand.path)
            self._record_error(source, progress, str(cand.path), "internal", message)

        scene_id = upsert_scene(self.conn, record, reader.name, status)
        upsert_location(
            self.conn,
            scene_id,
            FileLocation(
                source_id=source.id,
                path=str(cand.path),
                rel_path=cand.rel_path,
                container=_container_of(cand.path),
                size=cand.size,
                mtime=cand.mtime,
            ),
            status,
            message,
        )
        if self.quicklook_dir is not None and reader.provides_quicklook:
            self._store_quicklook(scene_id, record)
        progress.indexed += 1
        log.debug(
            "indexed",
            extra={
                "path": str(cand.path),
                "product_id": record.product_id,
                "status": str(status),
                "geometry": str(record.geometry_source),
                "seconds": round(time.perf_counter() - started, 3),
            },
        )
        return scene_id

    def _store_quicklook(self, scene_id: int, record: SceneRecord) -> None:
        assert self.quicklook_dir is not None
        name = None
        if record.quicklook is not None:
            try:
                name = quicklook.save(record.quicklook, self.quicklook_dir, record.product_id)
            except (OSError, ValueError) as exc:
                log.warning(
                    "quicklook not saved",
                    extra={"product_id": record.product_id, "error": str(exc)},
                )
        set_quicklook(
            self.conn, scene_id, name, record.quicklook.corners if record.quicklook else None
        )

    def _record_error(
        self, source: Source, progress: ScanProgress, path: str, kind: str, message: str
    ) -> None:
        progress.errors += 1
        log.warning(
            "scan error",
            extra={"source": source.name, "path": path, "kind": kind, "error": message},
        )
        self.conn.execute(
            "INSERT INTO scan_errors (scan_run_id, source_id, path, kind, message, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (progress.scan_run_id, source.id, path, kind, message, utcnow()),
        )

    def _finish_run(self, progress: ScanProgress) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE scan_runs SET finished_at = ?, status = ?, files_seen = ?, candidates = ?,"
                " indexed = ?, skipped = ?, missing = ?, errors = ?, message = ? WHERE id = ?",
                (
                    progress.finished_at,
                    progress.status,
                    progress.files_seen,
                    progress.candidates,
                    progress.indexed,
                    progress.skipped,
                    progress.missing,
                    progress.errors,
                    progress.message,
                    progress.scan_run_id,
                ),
            )

    def _emit(self, progress: ScanProgress) -> None:
        if self.on_progress is not None:
            try:
                self.on_progress(progress)
            except Exception:
                log.exception("progress callback failed")


def _under_any(rel_path: str, dirs: list[str]) -> bool:
    for d in dirs:
        if d in ("", "."):
            return True
        if rel_path == d or rel_path.startswith(d + "/"):
            return True
    return False
