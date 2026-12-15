"""Deleting duplicate copies: every refusal, the happy path, and that nothing else moves."""

from __future__ import annotations

import os
import shutil
import sys
import time

import pytest
from fastapi.testclient import TestClient

import orbis.deletion as deletion
from conftest import snapshot_tree
from enmap_fixtures import write_enmap_product, zip_product
from orbis.api.app import create_app
from orbis.config import Settings
from orbis.db import connect
from orbis.scanner import Scanner
from orbis.store import add_source, get_source
from prisma_fixtures import prisma_name, write_prisma_he5, zip_file

A = prisma_name("L1", "20210107160309", "20210107160313")
B = prisma_name("L2C", "20220101101010", "20220101101014")


@pytest.fixture
def env(tmp_path, monkeypatch):
    pc, nas, trash = tmp_path / "pc", tmp_path / "nas", tmp_path / "Trash"
    trash.mkdir()
    a = write_prisma_he5(pc / f"{A}.he5", "L1")
    write_prisma_he5(pc / f"{B}.he5", "L2C")
    zip_file(a, nas / "archive" / f"{A}.zip")
    settings = Settings(data_dir=tmp_path / "appdata", watch_interval_minutes=0)
    conn = connect(settings.db_path)
    scanner = Scanner(conn, cache_dir=settings.cache_dir)
    srcs = {n: add_source(conn, n, str(p)) for n, p in [("PC", pc), ("NAS", nas)]}
    for s in srcs.values():
        scanner.scan_source(s)
    conn.close()

    moved: list[str] = []

    def fake_trash(path: str) -> None:  # never the real Trash in tests
        moved.append(path)
        shutil.move(path, trash / os.path.basename(path))

    monkeypatch.setattr(deletion, "_to_trash", fake_trash)
    app = create_app(settings)
    app.state.client_is_local_override = True
    with TestClient(app) as client:
        yield {
            "client": client,
            "app": app,
            "src": {n: s.id for n, s in srcs.items()},
            "pc": pc,
            "nas": nas,
            "trash": trash,
            "moved": moved,
            "settings": settings,
        }


def copies(client, product_id=A):
    group = next(g for g in client.get("/api/duplicates").json() if g["product_id"] == product_id)
    return {loc["container"]: loc for loc in group["locations"]}


def allow(env, name="NAS", value=True):
    r = env["client"].patch(f"/api/sources/{env['src'][name]}", json={"allow_delete": value})
    assert r.status_code == 200 and r.json()["allow_delete"] is value


def request(env, keep, delete, path="delete", **extra):
    return env["client"].post(
        f"/api/duplicates/{path}", json={"keep": keep, "delete": delete, **extra}
    )


# -- refusals ------------------------------------------------------------------------------


def test_off_by_default_and_says_where_to_switch_it_on(env):
    c = copies(env["client"])
    assert c["zip"]["allow_delete"] is False
    r = request(env, c["he5"]["id"], [c["zip"]["id"]], "plan")
    assert r.status_code == 409 and "Switch it on in Sources" in r.json()["detail"]


def test_only_from_the_server_machine(env):
    allow(env)
    env["app"].state.client_is_local_override = False
    c = copies(env["client"])
    r = request(env, c["he5"]["id"], [c["zip"]["id"]])
    assert r.status_code == 403
    assert (env["nas"] / "archive" / f"{A}.zip").exists()


def test_never_while_scanning(env, monkeypatch):
    allow(env)
    monkeypatch.setattr(env["app"].state.scans, "status", lambda: {"running": True})
    c = copies(env["client"])
    r = request(env, c["he5"]["id"], [c["zip"]["id"]])
    assert r.status_code == 409 and "scan is running" in r.json()["detail"]


def test_cannot_delete_the_copy_it_keeps(env):
    allow(env)
    allow(env, "PC")
    c = copies(env["client"])
    r = request(env, c["zip"]["id"], [c["zip"]["id"]])
    assert r.status_code == 409 and "cannot also be deleted" in r.json()["detail"]


def test_kept_copy_must_be_the_same_product(env):
    allow(env)
    conn = connect(env["settings"].db_path)
    b_loc = conn.execute(
        "SELECT l.id FROM locations l JOIN scenes s ON s.id = l.scene_id WHERE s.product_id = ?",
        (B,),
    ).fetchone()[0]
    conn.close()
    r = request(env, b_loc, [copies(env["client"])["zip"]["id"]])
    assert r.status_code == 409 and "same product" in r.json()["detail"]


def test_kept_copy_must_still_be_there_and_unchanged(env):
    allow(env)
    c = copies(env["client"])
    kept = env["pc"] / f"{A}.he5"
    with kept.open("ab") as f:  # the copy to keep changed after the scan
        f.write(b"x")
    r = request(env, c["he5"]["id"], [c["zip"]["id"]])
    assert r.status_code == 409 and "changed since the last scan" in r.json()["detail"]
    kept.unlink()
    r = request(env, c["he5"]["id"], [c["zip"]["id"]])
    assert r.status_code == 409 and "cannot be reached" in r.json()["detail"]
    assert (env["nas"] / "archive" / f"{A}.zip").exists()
    assert env["moved"] == []


def test_copy_to_delete_must_be_unchanged(env):
    allow(env)
    c = copies(env["client"])
    z = env["nas"] / "archive" / f"{A}.zip"
    t = time.time() + 100
    os.utime(z, (t, t))
    r = request(env, c["he5"]["id"], [c["zip"]["id"]])
    assert r.status_code == 409 and "changed since the last scan" in r.json()["detail"]
    assert z.exists()


def test_same_file_through_two_paths_is_refused(tmp_path, monkeypatch):
    a = write_prisma_he5(tmp_path / "one" / f"{A}.he5", "L1")
    (tmp_path / "two").mkdir()
    os.link(a, tmp_path / "two" / f"{A}.he5")  # one file, two names
    conn = connect(tmp_path / "appdata" / "index.sqlite3")
    scanner = Scanner(conn, cache_dir=tmp_path / "appdata" / "cache")
    one = add_source(conn, "One", str(tmp_path / "one"))
    two = add_source(conn, "Two", str(tmp_path / "two"))
    scanner.scan_source(one)
    scanner.scan_source(two)
    conn.execute("UPDATE sources SET allow_delete = 1")
    ids = [r[0] for r in conn.execute("SELECT id FROM locations ORDER BY source_id")]
    with pytest.raises(deletion.DeletionRefused, match="same file"):
        deletion.plan(conn, ids[0], [ids[1]])
    conn.close()
    assert a.exists()


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_links_are_never_deleted(env):
    allow(env)
    c = copies(env["client"])
    z = env["nas"] / "archive" / f"{A}.zip"
    real = env["nas"].parent / "elsewhere.zip"
    shutil.move(z, real)
    z.symlink_to(real)
    r = request(env, c["he5"]["id"], [c["zip"]["id"]])
    assert r.status_code == 409  # pointing outside the source, or simply not a regular file
    assert "outside its source folder" in r.json()["detail"]
    assert real.exists() and z.is_symlink()
    # A link that stays inside the source is refused too.
    z.unlink()
    shutil.move(real, env["nas"] / "real.zip")
    z.symlink_to(env["nas"] / "real.zip")
    r = request(env, c["he5"]["id"], [c["zip"]["id"]])
    assert r.status_code == 409 and "not a regular file" in r.json()["detail"]
    assert (env["nas"] / "real.zip").exists()


def test_folders_are_never_deleted(tmp_path):
    meta = write_enmap_product(tmp_path / "unpacked")
    zip_product(meta, tmp_path / "zipped" / "delivery.zip")
    conn = connect(tmp_path / "appdata" / "index.sqlite3")
    scanner = Scanner(conn, cache_dir=tmp_path / "appdata" / "cache")
    for name in ("unpacked", "zipped"):
        scanner.scan_source(add_source(conn, name, str(tmp_path / name)))
    conn.execute("UPDATE sources SET allow_delete = 1")
    locs = {r["container"]: r["id"] for r in conn.execute("SELECT id, container FROM locations")}
    assert set(locs) == {"folder", "zip"}
    with pytest.raises(deletion.DeletionRefused, match="not folders"):
        deletion.plan(conn, locs["zip"], [locs["folder"]])
    conn.close()
    assert meta.exists()


# -- deleting ------------------------------------------------------------------------------


def test_plan_changes_nothing(env):
    allow(env)
    before = snapshot_tree(env["nas"])
    c = copies(env["client"])
    plan = request(env, c["he5"]["id"], [c["zip"]["id"]], "plan").json()
    assert plan["items"][0]["method"] == "trash"
    assert plan["bytes"] == c["zip"]["size"]
    assert plan["needs_permanent_confirmation"] is False
    assert snapshot_tree(env["nas"]) == before


def test_delete_to_trash_and_log(env):
    allow(env)
    pc_before = snapshot_tree(env["pc"])
    c = copies(env["client"])
    r = request(env, c["he5"]["id"], [c["zip"]["id"]])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["deleted"] == 1 and body["results"][0]["method"] == "trash"
    zpath = c["zip"]["path"]
    assert env["moved"] == [zpath]
    assert (env["trash"] / f"{A}.zip").exists() and not os.path.exists(zpath)
    assert snapshot_tree(env["pc"]) == pc_before  # the kept copy and B untouched
    assert all(g["product_id"] != A for g in env["client"].get("/api/duplicates").json())
    log = env["client"].get("/api/deletions").json()
    assert [(d["path"], d["method"], d["kept_path"]) for d in log] == [
        (zpath, "trash", c["he5"]["path"])
    ]
    # A rescan finds nothing to bring back and nothing missing; the kept copy stays indexed.
    conn = connect(env["settings"].db_path)
    nas = next(s for s in env["client"].get("/api/sources").json() if s["name"] == "NAS")
    Scanner(conn, cache_dir=env["settings"].cache_dir).scan_source(get_source(conn, nas["id"]))
    paths = [r[0] for r in conn.execute("SELECT path FROM locations")]
    conn.close()
    assert zpath not in paths and c["he5"]["path"] in paths
    assert env["client"].get("/api/missing").json() == []


def test_trash_failure_changes_nothing(env, monkeypatch):
    allow(env)

    def broken(path):
        raise OSError(5, "Trash unavailable")

    monkeypatch.setattr(deletion, "_to_trash", broken)
    c = copies(env["client"])
    body = request(env, c["he5"]["id"], [c["zip"]["id"]]).json()
    assert body["deleted"] == 0 and "Trash unavailable" in body["results"][0]["error"]
    assert os.path.exists(c["zip"]["path"])
    assert copies(env["client"])["zip"]["id"] == c["zip"]["id"]
    assert env["client"].get("/api/deletions").json() == []


def test_network_share_needs_permanent_confirmation(env, monkeypatch):
    allow(env)
    nas = str(env["nas"])
    monkeypatch.setattr(deletion, "is_network_path", lambda p: p.startswith(nas))
    (env["nas"] / "@Recycle").mkdir()
    c = copies(env["client"])
    plan = request(env, c["he5"]["id"], [c["zip"]["id"]], "plan").json()
    assert plan["needs_permanent_confirmation"] is True
    assert plan["items"][0]["method"] == "permanent"
    assert plan["items"][0]["recycle_folder"].endswith("@Recycle")

    r = request(env, c["he5"]["id"], [c["zip"]["id"]])
    assert r.status_code == 409 and "permanent" in r.json()["detail"]
    assert os.path.exists(c["zip"]["path"])

    body = request(env, c["he5"]["id"], [c["zip"]["id"]], confirm_permanent=True).json()
    assert body["results"][0]["method"] == "permanent"
    assert not os.path.exists(c["zip"]["path"]) and env["moved"] == []


def test_switching_off_again(env):
    allow(env)
    allow(env, value=False)
    c = copies(env["client"])
    assert request(env, c["he5"]["id"], [c["zip"]["id"]]).status_code == 409


def test_network_detection_on_this_machine(tmp_path):
    assert deletion.is_network_path(str(tmp_path)) is False
