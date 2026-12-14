import os
import shutil
import sqlite3
import sys
import time
import zipfile

import pytest

from conftest import snapshot_tree
from enmap_fixtures import write_enmap_product, zip_product
from orbis.readers import get_reader
from orbis.scanner import Scanner, is_excluded_dir
from orbis.store import add_source, duplicate_groups
from prisma_fixtures import prisma_name, write_corrupt, write_prisma_he5, zip_file

L1 = prisma_name("L1", "20210107160309", "20210107160313")
L2C = prisma_name("L2C", "20200311190810", "20200311190814")
L2D = prisma_name("L2D", "20210107160309", "20210107160313")
BAD = prisma_name("L1", "20220101000000", "20220101000004")


@pytest.fixture
def mixed_source(tmp_path):
    """A source folder with loose/zipped products, a duplicate, a corrupt file and noise."""
    root = tmp_path / "source"
    build = tmp_path / "build"
    write_prisma_he5(root / f"{L1}.he5", "L1")
    l2c = write_prisma_he5(build / f"{L2C}.he5", "L2C", center=(-122.39, 38.82))
    zip_file(l2c, root / "zipped" / f"{L2C}.zip", compression=zipfile.ZIP_DEFLATED)
    write_prisma_he5(root / "nested" / "deeper" / f"{L2D}.he5", "L2D")
    # Same stem, different extension: the L1 also exists as a stored zip in another folder.
    zip_file(root / f"{L1}.he5", root / "archive" / f"{L1}.zip", compression=zipfile.ZIP_STORED)
    write_corrupt(root / f"{BAD}.he5")
    # Noise that must be ignored.
    (root / "notes.txt").write_text("hello")
    (root / f"{L2C}.he5.aux.xml").write_text("<xml/>")
    (root / f"{L2C}_HCO_FULL.tif").write_bytes(b"II*\x00")
    write_prisma_he5(
        root / ".hidden" / f"{prisma_name('L2C', '20230101000000', '20230101000004')}.he5"
    )
    write_prisma_he5(
        root / "@eaDir" / f"{prisma_name('L2C', '20230202000000', '20230202000004')}.he5"
    )
    return root


def _scenes(conn):
    return {r["product_id"]: r for r in conn.execute("SELECT * FROM scenes")}


def _locations(conn):
    return {r["rel_path"]: r for r in conn.execute("SELECT * FROM locations")}


def test_first_scan_indexes_everything(conn, cache_dir, mixed_source):
    src = add_source(conn, "PC", str(mixed_source))
    result = Scanner(conn, cache_dir=cache_dir).scan_source(src)

    assert result.status == "done"
    assert result.candidates == 5
    assert result.indexed == 5
    assert result.errors == 1

    scenes = _scenes(conn)
    assert set(scenes) == {L1, L2C, L2D, BAD}
    for pid in (L1, L2C, L2D):
        assert scenes[pid]["geometry_source"] == "footprint", pid
        assert scenes[pid]["bbox_west"] is not None
    assert scenes[L2C]["cloud_cover"] is not None
    # The corrupt file is still listed, from its filename, with no geometry.
    assert scenes[BAD]["geometry_source"] == "none"
    assert scenes[BAD]["datetime_start"].startswith("2022-01-01T00:00:00")

    locs = _locations(conn)
    assert set(locs) == {
        f"{L1}.he5",
        f"archive/{L1}.zip",
        f"zipped/{L2C}.zip",
        f"nested/deeper/{L2D}.he5",
        f"{BAD}.he5",
    }
    assert locs[f"{BAD}.he5"]["index_status"] == "error"
    assert locs[f"zipped/{L2C}.zip"]["container"] == "zip"
    assert locs[f"{L1}.he5"]["path"] == str(mixed_source / f"{L1}.he5")

    errors = conn.execute("SELECT * FROM scan_errors").fetchall()
    assert len(errors) == 1 and errors[0]["kind"] == "read"

    groups = duplicate_groups(conn)
    assert [g["product_id"] for g in groups] == [L1]
    assert groups[0]["mixed_containers"] is True


def test_scan_is_read_only_and_cleans_cache(conn, cache_dir, mixed_source):
    before = snapshot_tree(mixed_source)
    Scanner(conn, cache_dir=cache_dir).scan_source(add_source(conn, "PC", str(mixed_source)))
    assert snapshot_tree(mixed_source) == before
    assert not cache_dir.exists() or list(cache_dir.rglob("*")) == []


def test_second_scan_skips_unchanged_files(conn, cache_dir, mixed_source):
    src = add_source(conn, "PC", str(mixed_source))
    Scanner(conn, cache_dir=cache_dir).scan_source(src)
    t0 = time.perf_counter()
    second = Scanner(conn, cache_dir=cache_dir).scan_source(src)
    elapsed = time.perf_counter() - t0
    assert second.status == "done"
    assert second.indexed == 0
    assert second.skipped == 5
    assert second.errors == 0  # the corrupt file is not re-read while unchanged
    assert elapsed < 1.0


def test_removed_file_is_marked_missing_then_restored(conn, cache_dir, mixed_source, tmp_path):
    src = add_source(conn, "PC", str(mixed_source))
    scanner = Scanner(conn, cache_dir=cache_dir)
    scanner.scan_source(src)

    stash = tmp_path / "stash.he5"
    shutil.move(mixed_source / "nested" / "deeper" / f"{L2D}.he5", stash)
    result = scanner.scan_source(src)
    assert result.missing == 1
    loc = _locations(conn)[f"nested/deeper/{L2D}.he5"]
    assert loc["missing"] == 1
    assert L2D in _scenes(conn)  # the scene stays in the index

    shutil.move(stash, mixed_source / "nested" / "deeper" / f"{L2D}.he5")
    scanner.scan_source(src)
    assert _locations(conn)[f"nested/deeper/{L2D}.he5"]["missing"] == 0


def test_changed_file_is_reindexed(conn, cache_dir, mixed_source):
    src = add_source(conn, "PC", str(mixed_source))
    scanner = Scanner(conn, cache_dir=cache_dir)
    scanner.scan_source(src)
    # Replace the corrupt file with a valid product of the same name.
    path = mixed_source / f"{BAD}.he5"
    path.unlink()
    write_prisma_he5(path, "L1")
    os.utime(path, (time.time() + 10, time.time() + 10))
    result = scanner.scan_source(src)
    assert result.indexed == 1
    assert _scenes(conn)[BAD]["geometry_source"] == "footprint"
    assert _locations(conn)[f"{BAD}.he5"]["index_status"] == "ok"


def test_unreachable_source_keeps_its_scenes(conn, cache_dir, mixed_source, tmp_path):
    src = add_source(conn, "NAS", str(mixed_source))
    scanner = Scanner(conn, cache_dir=cache_dir)
    scanner.scan_source(src)
    n_scenes = len(_scenes(conn))

    offline = tmp_path / "offline"
    mixed_source.rename(offline)  # simulate the share disappearing
    result = scanner.scan_source(src)
    assert result.status == "unreachable"
    assert len(_scenes(conn)) == n_scenes
    assert all(r["missing"] == 0 for r in _locations(conn).values())
    reachable = conn.execute("SELECT reachable FROM sources WHERE id = ?", (src.id,)).fetchone()[0]
    assert reachable == 0

    offline.rename(mixed_source)
    assert scanner.scan_source(src).status == "done"
    assert conn.execute("SELECT reachable FROM sources").fetchone()[0] == 1


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root ignores permissions")
def test_unlistable_folder_does_not_mark_files_missing(conn, cache_dir, mixed_source):
    src = add_source(conn, "PC", str(mixed_source))
    scanner = Scanner(conn, cache_dir=cache_dir)
    scanner.scan_source(src)
    nested = mixed_source / "nested"
    nested.chmod(0)
    try:
        result = scanner.scan_source(src)
    finally:
        nested.chmod(0o755)
    assert result.status == "done"
    assert result.errors == 1
    assert _locations(conn)[f"nested/deeper/{L2D}.he5"]["missing"] == 0


def test_scene_metadata_prefers_best_location(conn, cache_dir, tmp_path):
    """A filename-only copy must not overwrite a copy with a footprint, in either order."""
    a = tmp_path / "a"
    b = tmp_path / "b"
    write_corrupt(a / f"{L1}.he5")
    write_prisma_he5(b / f"{L1}.he5", "L1")
    scanner = Scanner(conn, cache_dir=cache_dir)
    scanner.scan_source(add_source(conn, "A", str(a)))
    assert _scenes(conn)[L1]["geometry_source"] == "none"
    scanner.scan_source(add_source(conn, "B", str(b)))
    assert _scenes(conn)[L1]["geometry_source"] == "footprint"
    # Re-reading the bad copy (changed mtime) does not downgrade the scene.
    os.utime(a / f"{L1}.he5", (time.time() + 10, time.time() + 10))
    scanner.scan_source(conn.execute("SELECT id FROM sources WHERE name='A'").fetchone()[0])
    assert _scenes(conn)[L1]["geometry_source"] == "footprint"
    assert conn.execute("SELECT COUNT(*) FROM locations").fetchone()[0] == 2


def test_progress_callback_and_scan_run_record(conn, cache_dir, mixed_source):
    seen = []
    src = add_source(conn, "PC", str(mixed_source))
    Scanner(conn, cache_dir=cache_dir, on_progress=lambda p: seen.append(p.status)).scan_source(src)
    assert seen[0] == "running" and seen[-1] == "done"
    run = conn.execute("SELECT * FROM scan_runs").fetchone()
    assert run["status"] == "done" and run["indexed"] == 5 and run["errors"] == 1
    assert run["finished_at"] is not None


def test_scan_all_skips_disabled_sources(conn, cache_dir, mixed_source, tmp_path):
    add_source(conn, "PC", str(mixed_source))
    add_source(conn, "Off", str(tmp_path / "nowhere"), enabled=False)
    results = Scanner(conn, cache_dir=cache_dir).scan_all()
    assert [r.source_name for r in results] == ["PC"]


@pytest.mark.parametrize(
    "name",
    [
        "#snapshot",
        "#SNAPSHOT",
        "@Recently-Snapshot",
        "@recently-snapshot",
        "~snapshot",
        "@GMT-2026.06.01-00.00.00",
        "@gmt-2026.06.01-00.00.00",
        ".snapshot",
        ".snapshots",
        ".zfs",
        "#recycle",
        "@Recycle",
        "$RECYCLE.BIN",
        "$Recycle.Bin",
        "RECYCLER",
        "@eaDir",
        "@tmp",
        "@sharebin",
        "@__thumb",
        ".@__thumb",
        "System Volume Information",
        "lost+found",
        "__MACOSX",
    ],
)
def test_snapshot_recycle_and_system_folders_are_excluded(name):
    assert is_excluded_dir(name)


@pytest.mark.parametrize(
    "name",
    ["HYSPEC", "PRISMA L1-L2", "snapshot", "Snapshots 2026", "recycle", "@GMT-2026", "tmp"],
)
def test_ordinary_folders_are_scanned(name):
    assert not is_excluded_dir(name)


def test_snapshot_and_recycle_copies_are_not_indexed(conn, cache_dir, tmp_path):
    """A NAS share seen from its root: only the live copy of each product is indexed."""
    root = tmp_path / "share"
    product = write_prisma_he5(root / "HYSPEC" / f"{L1}.he5", "L1")
    for folder in (
        "@Recently-Snapshot/GMT+01_2026-06-01_0000/HYSPEC",  # QNAP
        "#SNAPSHOT/GMT+02_2026-07-01/HYSPEC",  # Synology, other case
        "~snapshot/hourly.0/HYSPEC",  # NetApp
        "@GMT-2026.06.01-00.00.00/HYSPEC",  # Samba shadow copies
        ".zfs/snapshot/auto-2026-06-01/HYSPEC",  # TrueNAS
        "@Recycle",  # QNAP
        "#recycle/HYSPEC",  # Synology
        "$Recycle.Bin/S-1-5-21-1",  # Windows, as it is spelled on disk
    ):
        copy = root / folder / f"{L1}.he5"
        copy.parent.mkdir(parents=True)
        shutil.copy2(product, copy)
    write_prisma_he5(root / "Snapshots 2026" / f"{L2C}.he5", "L2C")  # an ordinary folder

    result = Scanner(conn, cache_dir=cache_dir).scan_source(add_source(conn, "NAS", str(root)))

    assert result.status == "done" and result.errors == 0
    assert set(_locations(conn)) == {f"HYSPEC/{L1}.he5", f"Snapshots 2026/{L2C}.he5"}
    assert duplicate_groups(conn) == []


def test_no_write_lock_is_held_while_files_are_read(
    conn, cache_dir, mixed_source, tmp_path, monkeypatch
):
    """Reading a product can take seconds over a NAS; the API must be able to write meanwhile."""
    # A zip with a name no reader knows: it is looked inside, and that is recorded, mid-walk.
    zip_product(write_enmap_product(tmp_path / "build"), mixed_source / "download.zip")
    db_path = conn.execute("PRAGMA database_list").fetchone()["file"]
    other = sqlite3.connect(db_path, timeout=0, isolation_level=None)
    reads: list[tuple[str, bool]] = []

    def watch(reader_name: str) -> None:
        reader = get_reader(reader_name)
        original = reader.read_metadata

        def read_metadata(path, ctx):
            reads.append((path.name, conn.in_transaction))
            other.execute("BEGIN IMMEDIATE")  # what any write by the API needs; fails if locked
            other.execute("ROLLBACK")
            return original(path, ctx)

        monkeypatch.setattr(reader, "read_metadata", read_metadata)

    watch("prisma")
    watch("enmap")
    try:
        result = Scanner(conn, cache_dir=cache_dir, quicklook_dir=tmp_path / "ql").scan_source(
            add_source(conn, "PC", str(mixed_source))
        )
    finally:
        other.close()

    assert result.status == "done" and result.indexed == 6
    assert len(reads) == 6 and "download.zip" in {name for name, _ in reads}
    assert [name for name, open_tx in reads if open_tx] == []
    assert conn.execute("SELECT COUNT(*) FROM scenes WHERE quicklook IS NOT NULL").fetchone()[0]
