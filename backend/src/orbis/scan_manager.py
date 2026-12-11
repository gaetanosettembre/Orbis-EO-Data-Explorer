"""Runs scans in one background thread, one source at a time, and exposes progress."""

from __future__ import annotations

import logging
import threading
from collections import deque
from dataclasses import replace
from pathlib import Path
from typing import Any

from orbis.db import connect
from orbis.scanner import Scanner, ScanProgress
from orbis.store import list_sources

log = logging.getLogger(__name__)


class ScanManager:
    def __init__(self, db_path: Path, cache_dir: Path, quicklook_dir: Path | None = None) -> None:
        self.db_path = db_path
        self.cache_dir = cache_dir
        self.quicklook_dir = quicklook_dir
        self._lock = threading.Lock()
        self._queue: deque[int] = deque()
        self._current: ScanProgress | None = None
        self._recent: deque[ScanProgress] = deque(maxlen=20)
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._idle = threading.Event()
        self._idle.set()

    # -- public API ---------------------------------------------------------------------

    def enqueue(self, source_ids: list[int] | None = None) -> dict[str, Any]:
        """Queue sources for scanning (None = all enabled). Already queued ones are kept once."""
        if source_ids is None:
            conn = connect(self.db_path, run_migrations=False)
            try:
                source_ids = [s.id for s in list_sources(conn) if s.enabled]
            finally:
                conn.close()
        with self._lock:
            running = self._current.source_id if self._current else None
            for sid in source_ids:
                if sid not in self._queue and sid != running:
                    self._queue.append(sid)
            if self._queue and self._thread is None:
                self._cancel.clear()
                self._idle.clear()
                self._thread = threading.Thread(target=self._run, name="orbis-scan", daemon=True)
                self._thread.start()
        return self.status()

    def cancel(self) -> dict[str, Any]:
        """Stop the running scan (after the current file) and drop the queue."""
        with self._lock:
            self._queue.clear()
            if self._current is not None:
                self._cancel.set()
        return self.status()

    def status(self) -> dict[str, Any]:
        with self._lock:
            current = self._current.as_dict() if self._current else None
            return {
                "running": current is not None or bool(self._queue),
                "current": current,
                "queued_source_ids": list(self._queue),
                "recent": [p.as_dict() for p in reversed(self._recent)],
            }

    def wait_idle(self, timeout: float | None = None) -> bool:
        return self._idle.wait(timeout)

    def shutdown(self, timeout: float = 5.0) -> None:
        with self._lock:
            thread = self._thread
        self.cancel()
        if thread is not None:
            thread.join(timeout)

    # -- worker -------------------------------------------------------------------------

    def _on_progress(self, progress: ScanProgress) -> None:
        with self._lock:
            self._current = replace(progress)  # snapshot, safe to read from other threads

    def _run(self) -> None:
        conn = connect(self.db_path, run_migrations=False)
        try:
            scanner = Scanner(
                conn,
                cache_dir=self.cache_dir,
                on_progress=self._on_progress,
                cancel=self._cancel,
                quicklook_dir=self.quicklook_dir,
            )
            while True:
                with self._lock:
                    if not self._queue or self._cancel.is_set():
                        # Exit under the lock so enqueue() sees a consistent "no worker" state.
                        self._queue.clear()
                        self._current = None
                        self._thread = None
                        self._idle.set()
                        return
                    source_id = self._queue.popleft()
                try:
                    result = scanner.scan_source(source_id)
                except Exception:  # e.g. source deleted while queued
                    log.exception("scan could not start", extra={"source_id": source_id})
                    continue
                with self._lock:
                    self._recent.append(replace(result))
                    self._current = None
        except Exception:
            log.exception("scan worker crashed")
            with self._lock:
                self._current = None
                self._thread = None
                self._idle.set()
        finally:
            conn.close()
