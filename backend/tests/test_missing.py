"""Missing files: listed after a rescan, forgotten on request, never confused with offline."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from conftest import snapshot_tree
from orbis.api.app import create_app
from orbis.config import Settings
from orbis.db import connect
from orbis.scanner import Scanner
from orbis.store import add_source
from prisma_fixtures import prisma_name, write_prisma_he5, zip_file

A = prisma_name("L1", "20210107160309", "20210107160313")
B = prisma_name("L2C", "20220101101010", "20220101101014")


@pytest.fixture
def setup(tmp_path):
    pc, nas = tmp_path / "pc", tmp_path / "nas"
    a = write_prisma_he5(pc / f"{A}.he5", "L1")
    write_prisma_he5(pc / f"{B}.he5", "L2C")
    zip_file(a, nas / f"{A}.zip")
    settings = Settings(data_dir=tmp_path / "appdata", watch_interval_minutes=0)
    conn = connect(settings.db_path)
    scanner = Scanner(conn, cache_dir=settings.cache_dir, quicklook_dir=settings.quicklook_dir)
    pc_src, nas_src = add_source(conn, "PC", str(pc)), add_source(conn, "NAS", str(nas))
    scanner.scan_source(pc_src)
    scanner.scan_source(nas_src)
    # The user deletes two files on the PC (test setup, outside Orbis); the NAS goes offline.
    (pc / f"{A}.he5").unlink()
    (pc / f"{B}.he5").unlink()
    scanner.scan_source(pc_src)
    nas.rename(tmp_path / "nas-off")
    scanner.scan_source(nas_src)
    conn.close()
    with TestClient(create_app(settings)) as client:
        yield client, settings, tmp_path


def test_lists_missing_files_with_their_other_copies(setup):
    client, _, _ = setup
    rows = client.get("/api/missing").json()
    assert {(r["product_id"], r["source"], r["other_copies"]) for r in rows} == {
        (A, "PC", 1),  # the zip on the (offline) NAS is not missing, just unreachable
        (B, "PC", 0),
    }


def test_forget_one_then_all(setup):
    client, settings, tmp_path = setup
    before = snapshot_tree(tmp_path / "nas-off")
    rows = client.get("/api/missing").json()
    a = next(r for r in rows if r["product_id"] == A)

    assert client.post("/api/missing/forget", json={"location_ids": [a["id"]]}).json() == {
        "files": 1,
        "scenes": 0,  # A keeps its NAS copy
    }
    assert [r["product_id"] for r in client.get("/api/missing").json()] == [B]
    assert client.get(f"/api/scenes/{a['scene_id']}").status_code == 200

    assert client.post("/api/missing/forget", json={}).json() == {"files": 1, "scenes": 1}
    assert client.get("/api/missing").json() == []
    ids = {f["properties"]["product_id"] for f in client.get("/api/scenes").json()["features"]}
    assert ids == {A}
    assert snapshot_tree(tmp_path / "nas-off") == before  # only the index changed
    on_disk = {p.name for p in settings.quicklook_dir.glob("*.png")}
    assert all(B not in name for name in on_disk)  # B's preview went with it


def test_forget_ignores_files_that_are_not_missing(setup):
    client, _, _ = setup
    conn = connect(setup[1].db_path)
    present = conn.execute("SELECT id FROM locations WHERE missing = 0").fetchall()
    conn.close()
    resp = client.post("/api/missing/forget", json={"location_ids": [r[0] for r in present]})
    assert resp.json() == {"files": 0, "scenes": 0}
