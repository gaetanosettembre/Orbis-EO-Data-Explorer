"""Periodic rescans of sources marked ``watch``.

File-system events are unreliable on network shares (SMB/NFS), and an incremental scan of an
unchanged folder only compares names, sizes and modification times, so polling is both
simpler and more dependable than an event-based watcher.
"""

from __future__ import annotations

import logging
import threading

from orbis.db import connect
from orbis.scan_manager import ScanManager
from orbis.store import list_sources

log = logging.getLogger(__name__)


class Watcher:
    def __init__(self, scans: ScanManager, interval_minutes: float) -> None:
        self.scans = scans
        self.interval_s = interval_minutes * 60
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def enabled(self) -> bool:
        return self.interval_s > 0

    def start(self) -> None:
        if not self.enabled or self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="orbis-watch", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)
            self._thread = None

    def tick(self) -> list[int]:
        """Queue every enabled, watched source; returns their ids."""
        conn = connect(self.scans.db_path, run_migrations=False)
        try:
            ids = [s.id for s in list_sources(conn) if s.enabled and s.watch]
        finally:
            conn.close()
        if ids:
            self.scans.enqueue(ids)
        return ids

    def _run(self) -> None:
        # The first rescan comes one interval after startup: a scan at startup is the user's call.
        while not self._stop.wait(self.interval_s):
            try:
                ids = self.tick()
                if ids:
                    log.info("watch rescan queued", extra={"source_ids": ids})
            except Exception:
                log.exception("watch rescan failed")
