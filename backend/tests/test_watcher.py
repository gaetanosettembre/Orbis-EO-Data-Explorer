from __future__ import annotations

import time

import pytest

from orbis.config import ConfigError, load_settings
from orbis.scan_manager import ScanManager
from orbis.store import add_source, update_source
from orbis.watcher import Watcher
from prisma_fixtures import prisma_name, write_prisma_he5


def _locations(conn, source_id: int) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM locations WHERE source_id = ? AND missing = 0", (source_id,)
    ).fetchone()[0]


@pytest.fixture
def setup(tmp_path, conn, cache_dir):
    watched_dir, plain_dir = tmp_path / "watched", tmp_path / "plain"
    watched_dir.mkdir()
    plain_dir.mkdir()
    watched = add_source(conn, "Watched", str(watched_dir), watch=True).id
    plain = add_source(conn, "Plain", str(plain_dir)).id
    scans = ScanManager(tmp_path / "appdata" / "index.sqlite3", cache_dir)
    yield conn, scans, (watched, watched_dir), (plain, plain_dir)
    scans.shutdown()


def test_tick_rescans_only_watched_enabled_sources(setup):
    conn, scans, (watched, watched_dir), (plain, plain_dir) = setup
    write_prisma_he5(watched_dir / f"{prisma_name('L2D')}.he5", level="L2D")
    write_prisma_he5(plain_dir / f"{prisma_name('L1')}.he5", level="L1")
    watcher = Watcher(scans, interval_minutes=10)

    assert watcher.tick() == [watched]
    assert scans.wait_idle(30)
    assert _locations(conn, watched) == 1
    assert _locations(conn, plain) == 0  # not watched: left for a manual scan

    update_source(conn, watched, enabled=False)
    assert watcher.tick() == []


def test_background_thread_picks_up_new_files(setup):
    conn, scans, (watched, watched_dir), _ = setup
    watcher = Watcher(scans, interval_minutes=0.002)  # ~0.1 s
    watcher.start()
    try:
        write_prisma_he5(watched_dir / f"{prisma_name('L2C')}.he5", level="L2C")
        deadline = time.monotonic() + 30
        while _locations(conn, watched) == 0 and time.monotonic() < deadline:
            time.sleep(0.05)
        assert _locations(conn, watched) == 1
    finally:
        watcher.stop()


def test_zero_interval_disables_the_watcher(setup):
    _, scans, _, _ = setup
    watcher = Watcher(scans, interval_minutes=0)
    watcher.start()
    assert not watcher.enabled and watcher._thread is None


def test_watch_interval_from_config(tmp_path):
    (tmp_path / "config.toml").write_text("[watch]\ninterval_minutes = 2.5\n", encoding="utf-8")
    assert load_settings(tmp_path).watch_interval_minutes == 2.5
    (tmp_path / "config.toml").write_text("[watch]\ninterval_minutes = -1\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="negative"):
        load_settings(tmp_path)
    (tmp_path / "config.toml").write_text("", encoding="utf-8")
    assert load_settings(tmp_path).watch_interval_minutes == 10
