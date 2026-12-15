"""API tests: every filter and the edge cases (null cloud cover, no geometry, unreachable)."""

from __future__ import annotations

import sqlite3
import zipfile

import numpy as np
import pytest
from fastapi.testclient import TestClient

import orbis.db
from orbis.api.app import create_app, is_database_busy
from orbis.config import Settings
from orbis.db import connect
from orbis.scanner import Scanner
from orbis.store import add_source
from prisma_fixtures import prisma_name, swath_grid, write_corrupt, write_prisma_he5, zip_file

CUBA = (-79.81, 21.83)

A = prisma_name("L1", "20210107160309", "20210107160313")  # PC + NAS(zip), cc 1.86
B = prisma_name("L2C", "20200311190810", "20200311190814")  # PC, cc 3.5, California
C = prisma_name("L2D", "20210419153012", "20210419153016")  # PC, cc unknown, overlaps A
D = prisma_name("L1", "20220101000000", "20220101000004")  # PC, corrupt: no geometry
E = prisma_name("L2C", "20200930190711", "20200930190716")  # NAS only, cc 50
F = prisma_name("L1", "20190505101010", "20190505101014")  # PC, crosses the antimeridian


def _iso(name: str) -> tuple[str, str]:
    parts = name.split("_")
    s, e = parts[-3], parts[-2]

    def fmt(t: str) -> str:
        return f"{t[:4]}-{t[4:6]}-{t[6:8]}T{t[8:10]}:{t[10:12]}:{t[12:14]}.000000"

    return fmt(s), fmt(e)


def _product(path, level, name, **kw):
    start, stop = _iso(name)
    return write_prisma_he5(path / f"{name}.he5", level, start_iso=start, stop_iso=stop, **kw)


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("api")
    pc, nas = tmp / "pc", tmp / "nas"
    a = _product(pc, "L1", A, center=CUBA, l1_cc_pct=1.86)
    _product(pc / "west", "L2C", B, center=(-122.39, 38.82), cloudy_pct=3.5)
    _product(pc / "nested", "L2D", C, center=CUBA, cloudy_pct=None, l1_cc_pct=None)
    write_corrupt(pc / f"{D}.he5")
    lat, lon = swath_grid(179.95, -16.5, size=30, half_extent=0.2)
    _product(pc, "L1", F, grid=(lat, ((lon + 180) % 360) - 180), l1_cc_pct=1.86)
    _product(nas, "L2C", E, center=(10.0, 45.0), cloudy_pct=50.0)
    zip_file(a, nas / "archive" / f"{A}.zip", compression=zipfile.ZIP_DEFLATED)

    settings = Settings(data_dir=tmp / "appdata")
    conn = connect(settings.db_path)
    scanner = Scanner(conn, cache_dir=settings.cache_dir)
    pc_src = add_source(conn, "PC", str(pc))
    nas_src = add_source(conn, "NAS", str(nas))
    scanner.scan_source(pc_src)
    scanner.scan_source(nas_src)
    nas.rename(tmp / "nas-offline")  # the NAS goes away
    assert scanner.scan_source(nas_src).status == "unreachable"
    conn.close()

    app = create_app(settings)
    with TestClient(app) as client:
        yield {"client": client, "app": app, "pc": pc_src.id, "nas": nas_src.id, "tmp": tmp}


@pytest.fixture
def client(env):
    return env["client"]


def ids(resp) -> set[str]:
    assert resp.status_code == 200, resp.text
    body = resp.json()
    feats = body["features"] if isinstance(body, dict) else body
    return {f["properties"]["product_id"] for f in feats}


# -- system --------------------------------------------------------------------------------


def test_health(client, env):
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["scenes"] == 6
    assert body["schema_version"] >= 1
    assert body["client_is_local"] is False  # TestClient is not a loopback address
    assert body["lan_exposed"] is False
    env["app"].state.client_is_local_override = True
    try:
        assert client.get("/api/health").json()["client_is_local"] is True
    finally:
        env["app"].state.client_is_local_override = None


def test_openapi_documents_all_endpoints(client):
    paths = client.get("/api/openapi.json").json()["paths"]
    for p in [
        "/api/health",
        "/api/info",
        "/api/facets",
        "/api/sources",
        "/api/sources/{source_id}",
        "/api/sources/{source_id}/check",
        "/api/scans",
        "/api/scans/status",
        "/api/scans/cancel",
        "/api/scans/runs",
        "/api/scenes",
        "/api/scenes/at",
        "/api/scenes/timeline",
        "/api/scenes/{scene_id}",
        "/api/scenes/{scene_id}/quicklook",
        "/api/duplicates",
        "/api/storage",
        "/api/locations/{location_id}/reveal",
        "/api/errors",
    ]:
        assert p in paths, p
    assert client.get("/api/docs").status_code == 200


def test_facets(client):
    f = client.get("/api/facets").json()
    assert f["missions"] == ["PRISMA"]
    assert {(lv["level"], lv["count"]) for lv in f["levels"]} == {("L1", 3), ("L2C", 2), ("L2D", 1)}
    assert f["total"] == 6
    assert f["unknown_cloud"] == 2  # C and the corrupt D
    assert f["no_geometry"] == 1
    assert f["date_min"].startswith("2019-05-05")
    assert f["date_max"].startswith("2022-01-01")


# -- scene search --------------------------------------------------------------------------


def test_all_scenes_geojson(client):
    body = client.get("/api/scenes").json()
    assert body["type"] == "FeatureCollection"
    assert body["numberMatched"] == len(body["features"]) == 6
    by_id = {f["properties"]["product_id"]: f for f in body["features"]}
    assert by_id[D]["geometry"] is None
    assert by_id[D]["properties"]["geometry_source"] == "none"
    assert by_id[A]["geometry"]["type"] == "Polygon"
    assert by_id[F]["geometry"]["type"] == "MultiPolygon"
    assert by_id[A]["properties"]["duplicate"] is True
    assert by_id[A]["properties"]["mixed_containers"] is True
    assert by_id[A]["properties"]["sources"] == ["NAS", "PC"]
    starts = [f["properties"]["datetime_start"] for f in body["features"]]
    assert starts == sorted(starts, reverse=True)  # newest first


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"mission": "PRISMA"}, {A, B, C, D, E, F}),
        ({"mission": "ENMAP"}, set()),
        ({"level": "L2C"}, {B, E}),
        ({"level": "l2c"}, {B, E}),
        ({"level": ["L1", "L2D"]}, {A, C, D, F}),
        ({"date_from": "2021-01-07", "date_to": "2021-01-07"}, {A}),
        ({"date_from": "2021-01-08"}, {C, D}),
        ({"date_to": "2020-03-11"}, {B, F}),
        ({"cloud_min": 1, "cloud_max": 5}, {A, B, F, C, D}),
        ({"cloud_min": 1, "cloud_max": 5, "include_unknown_cloud": False}, {A, B, F}),
        ({"include_unknown_cloud": False}, {A, B, E, F}),
        ({"cloud_min": 10, "include_unknown_cloud": False}, {E}),
        ({"cloud_max": 0, "include_unknown_cloud": True}, {C, D}),
        ({"reachability": "unreachable"}, {E}),
        ({"reachability": "reachable"}, {A, B, C, D, F}),
        ({"q": "20200311"}, {B}),
        ({"q": "prs_l2d"}, {C}),
        ({"q": "nested/"}, {C}),  # matches the file path
        ({"q": "archive"}, {A}),
        ({"q": "100%"}, set()),  # LIKE wildcards are escaped
        ({"q": "_"}, {A, B, C, D, E, F}),  # literal underscore, present in every ID
        ({"level": "L2C", "reachability": "reachable"}, {B}),
    ],
)
def test_filters(client, params, expected):
    assert ids(client.get("/api/scenes", params=params)) == expected


def test_source_filter(client, env):
    assert ids(client.get("/api/scenes", params={"source": env["nas"]})) == {A, E}
    assert ids(client.get("/api/scenes", params={"source": [env["nas"], env["pc"]]})) == {
        A,
        B,
        C,
        D,
        E,
        F,
    }
    assert ids(client.get("/api/scenes", params={"source": 9999})) == set()


@pytest.mark.parametrize(
    "params",
    [
        {"cloud_min": 50, "cloud_max": 10},
        {"cloud_max": 101},
        {"cloud_min": -1},
        {"date_from": "2021-02-01", "date_to": "2021-01-01"},
        {"date_from": "not-a-date"},
        {"reachability": "sometimes"},
        {"source": "abc"},
    ],
)
def test_invalid_filters_are_rejected(client, params):
    assert client.get("/api/scenes", params=params).status_code == 422


# -- point lookup --------------------------------------------------------------------------


def test_scenes_at_point_returns_all_overlaps(client):
    assert ids(client.get("/api/scenes/at", params={"lon": CUBA[0], "lat": CUBA[1]})) == {A, C}


def test_scenes_at_point_respects_filters(client):
    params = {"lon": CUBA[0], "lat": CUBA[1], "level": "L2D"}
    assert ids(client.get("/api/scenes/at", params=params)) == {C}


def test_scenes_at_empty_point(client):
    assert ids(client.get("/api/scenes/at", params={"lon": 0, "lat": 0})) == set()


@pytest.mark.parametrize("lon", [179.99, -179.99, 539.99])
def test_scenes_at_point_across_antimeridian(client, lon):
    assert ids(client.get("/api/scenes/at", params={"lon": lon, "lat": -16.5})) == {F}


def test_scenes_at_point_requires_coordinates(client):
    assert client.get("/api/scenes/at", params={"lon": 10}).status_code == 422
    assert client.get("/api/scenes/at", params={"lon": 10, "lat": 95}).status_code == 422


# -- detail, duplicates, reveal ------------------------------------------------------------


def _scene_id(client, product_id):
    feats = client.get("/api/scenes", params={"q": product_id}).json()["features"]
    return next(f["id"] for f in feats if f["properties"]["product_id"] == product_id)


def test_scene_detail_with_locations(client):
    detail = client.get(f"/api/scenes/{_scene_id(client, A)}").json()
    assert detail["product_id"] == A and detail["reader"] == "prisma"
    assert detail["properties"]["prisma:Processor_Version"] == "4.5-0"
    assert detail["mixed_containers"] is True and detail["duplicate"] is True
    locs = {loc["container"]: loc for loc in detail["locations"]}
    assert locs["he5"]["source"] == "PC" and locs["he5"]["reachable"] is True
    assert locs["zip"]["source"] == "NAS" and locs["zip"]["reachable"] is False
    assert locs["zip"]["source_reachable"] is False and locs["zip"]["missing"] is False
    assert locs["he5"]["size"] > 0 and locs["he5"]["path"].endswith(f"{A}.he5")
    assert detail["reachable"] is True


def test_scene_detail_of_unreadable_file(client):
    detail = client.get(f"/api/scenes/{_scene_id(client, D)}").json()
    assert detail["geometry"] is None and detail["cloud_cover"] is None
    assert detail["locations"][0]["index_status"] == "error"
    assert detail["locations"][0]["index_message"]


def test_scene_detail_of_unreachable_only_scene(client):
    detail = client.get(f"/api/scenes/{_scene_id(client, E)}").json()
    assert detail["reachable"] is False


def test_scene_detail_404(client):
    assert client.get("/api/scenes/999999").status_code == 404


def test_duplicates(client):
    groups = client.get("/api/duplicates").json()
    assert [g["product_id"] for g in groups] == [A]
    assert groups[0]["mixed_containers"] is True
    assert {loc["container"] for loc in groups[0]["locations"]} == {"he5", "zip"}


def test_reveal_refused_for_remote_clients(client):
    loc_id = client.get(f"/api/scenes/{_scene_id(client, A)}").json()["locations"][0]["id"]
    resp = client.post(f"/api/locations/{loc_id}/reveal")
    assert resp.status_code == 403
    assert "same machine" in resp.json()["detail"]


def test_reveal_for_local_clients(client, env, monkeypatch):
    calls = []
    monkeypatch.setattr("orbis.api.routes.reveal_in_file_manager", calls.append)
    env["app"].state.client_is_local_override = True
    try:
        detail = client.get(f"/api/scenes/{_scene_id(client, A)}").json()
        loc = next(x for x in detail["locations"] if x["container"] == "he5")
        assert client.post(f"/api/locations/{loc['id']}/reveal").status_code == 200
        assert calls == [loc["path"]]
        assert client.post("/api/locations/999999/reveal").status_code == 404
    finally:
        env["app"].state.client_is_local_override = None


# -- errors --------------------------------------------------------------------------------


def test_error_log(client, env):
    errors = client.get("/api/errors").json()
    assert len(errors) == 1
    assert errors[0]["path"].endswith(f"{D}.he5") and errors[0]["source"] == "PC"
    assert client.get("/api/errors", params={"source_id": env["nas"]}).json() == []


# -- sources and scans (mutating: use their own app) ---------------------------------------


@pytest.fixture
def fresh(tmp_path):
    app = create_app(Settings(data_dir=tmp_path / "appdata"))
    with TestClient(app) as c:
        yield c, app, tmp_path


def test_sources_crud(fresh):
    client, _, tmp = fresh
    folder = tmp / "data"
    folder.mkdir()
    r = client.post("/api/sources", json={"name": "PC", "root_path": str(folder)})
    assert r.status_code == 201
    src = r.json()
    assert src["origin"] == "user" and src["reachable"] is None and src["n_locations"] == 0

    assert (
        client.post("/api/sources", json={"name": "PC", "root_path": str(folder)}).status_code
        == 400
    )
    assert (
        client.post("/api/sources", json={"name": "X", "root_path": "rel/path"}).status_code == 400
    )
    assert (
        client.post("/api/sources", json={"name": "", "root_path": str(folder)}).status_code == 422
    )

    r = client.patch(f"/api/sources/{src['id']}", json={"name": "Laptop", "watch": True})
    assert r.status_code == 200 and r.json()["name"] == "Laptop" and r.json()["watch"] is True
    assert client.patch("/api/sources/999", json={"watch": True}).status_code == 404

    assert client.post(f"/api/sources/{src['id']}/check").json()["reachable"] is True
    folder.rename(tmp / "gone")
    assert client.post(f"/api/sources/{src['id']}/check").json()["reachable"] is False

    assert [s["name"] for s in client.get("/api/sources").json()] == ["Laptop"]
    assert client.delete(f"/api/sources/{src['id']}").status_code == 204
    assert client.delete(f"/api/sources/{src['id']}").status_code == 404
    assert client.get("/api/sources").json() == []


def test_overlapping_source_is_refused_with_its_reason(fresh):
    client, _, tmp = fresh
    assert (
        client.post("/api/sources", json={"name": "NAS", "root_path": str(tmp)}).status_code == 201
    )
    r = client.post("/api/sources", json={"name": "Sub", "root_path": str(tmp / "PRISMA")})
    assert r.status_code == 400
    assert "inside the folder of source 'NAS'" in r.json()["detail"]


def test_busy_index_answers_503_then_recovers(fresh, monkeypatch):
    """While a scan holds the write lock, writes get a clear, retryable 503 and reads work."""
    client, app, tmp = fresh
    monkeypatch.setattr(orbis.db, "BUSY_TIMEOUT_SECONDS", 0.05)
    body = {"name": "PC", "root_path": str(tmp / "data")}
    holder = sqlite3.connect(app.state.settings.db_path, isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")
    try:
        r = client.post("/api/sources", json=body)
        assert client.get("/api/sources").status_code == 200  # readers are never blocked
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert r.status_code == 503
    assert r.headers["retry-after"] == "5"
    assert "busy" in r.json()["detail"]
    assert client.post("/api/sources", json=body).status_code == 201


def test_other_database_errors_are_not_reported_as_busy(tmp_path):
    app = create_app(Settings(data_dir=tmp_path / "appdata"), static_dir=None)

    @app.get("/api/boom")
    def boom() -> None:
        raise sqlite3.OperationalError("no such table: nowhere")

    with TestClient(app, raise_server_exceptions=False) as c:
        assert c.get("/api/boom").status_code == 500


def test_is_database_busy(tmp_path):
    db = tmp_path / "x.sqlite3"
    a = sqlite3.connect(db, isolation_level=None)
    b = sqlite3.connect(db, timeout=0, isolation_level=None)
    a.execute("BEGIN IMMEDIATE")
    with pytest.raises(sqlite3.OperationalError) as caught:
        b.execute("BEGIN IMMEDIATE")
    a.execute("ROLLBACK")
    a.close()
    b.close()
    assert is_database_busy(caught.value)
    assert not is_database_busy(sqlite3.OperationalError("no such table: x"))


def test_scan_lifecycle(fresh):
    client, app, tmp = fresh
    folder = tmp / "data"
    _product(folder, "L2C", B, center=(-122.39, 38.82))
    write_corrupt(folder / f"{D}.he5")
    src = client.post("/api/sources", json={"name": "PC", "root_path": str(folder)}).json()

    assert client.post("/api/scans", json={"source_ids": [999]}).status_code == 404
    r = client.post("/api/scans", json={"source_ids": [src["id"]]})
    assert r.status_code == 202
    assert app.state.scans.wait_idle(timeout=30)

    status_ = client.get("/api/scans/status").json()
    assert status_["running"] is False and status_["current"] is None
    last = status_["recent"][0]
    assert last["status"] == "done" and last["indexed"] == 2 and last["errors"] == 1

    runs = client.get("/api/scans/runs").json()
    assert runs[0]["source"] == "PC" and runs[0]["status"] == "done"
    assert client.get("/api/scenes").json()["numberMatched"] == 2
    srcs = client.get("/api/sources").json()
    assert srcs[0]["n_locations"] == 2 and srcs[0]["n_errors"] == 1
    assert srcs[0]["reachable"] is True

    # Scan all (no body): incremental, nothing re-read.
    assert client.post("/api/scans").status_code == 202
    assert app.state.scans.wait_idle(timeout=30)
    assert client.get("/api/scans/status").json()["recent"][0]["skipped"] == 2

    assert client.post("/api/scans/cancel").json()["running"] is False
    assert client.delete("/api/errors").status_code == 204
    assert client.get("/api/errors").json() == []


def test_config_sources_are_synced_at_startup(tmp_path):
    data = tmp_path / "appdata"
    data.mkdir()
    (data / "config.toml").write_text(
        f"[[sources]]\nname = 'Cfg'\npath = '{(tmp_path / 'x').as_posix()}'\n", encoding="utf-8"
    )
    from orbis.config import load_settings

    with TestClient(create_app(load_settings(data))) as client:
        srcs = client.get("/api/sources").json()
    assert [(s["name"], s["origin"]) for s in srcs] == [("Cfg", "config")]


def test_feature_bbox_is_consistent_with_geometry(client):
    for f in client.get("/api/scenes").json()["features"]:
        if f["geometry"] is None:
            assert f["bbox"] is None
            continue
        _, s, _, n = f["bbox"]
        rings = (
            [f["geometry"]["coordinates"][0]]
            if f["geometry"]["type"] == "Polygon"
            else [p[0] for p in f["geometry"]["coordinates"]]
        )
        lats = np.array([pt[1] for r in rings for pt in r])
        assert s == pytest.approx(lats.min()) and n == pytest.approx(lats.max())


def test_serves_built_frontend(tmp_path):
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<!doctype html><title>UI</title>", encoding="utf-8")
    app = create_app(Settings(data_dir=tmp_path / "appdata"), static_dir=static)
    with TestClient(app) as c:
        assert "<title>UI</title>" in c.get("/").text
        big = c.get("/api/openapi.json", headers={"Accept-Encoding": "gzip"})
        assert big.headers.get("content-encoding") == "gzip"
        assert c.get("/api/health").json()["status"] == "ok"
        assert c.get("/api/nope").status_code == 404


def test_explains_missing_frontend(tmp_path):
    app = create_app(Settings(data_dir=tmp_path / "appdata"), static_dir=tmp_path / "none")
    with TestClient(app) as c:
        assert "npm run build" in c.get("/").text


# -- timeline ------------------------------------------------------------------------------


def _months(resp) -> dict[str, dict[str, int]]:
    assert resp.status_code == 200, resp.text
    return {m["month"]: m["counts"] for m in resp.json()["months"]}


def test_timeline_counts_per_month_and_level(client):
    body = client.get("/api/scenes/timeline").json()
    assert body["undated"] == 0
    assert _months(client.get("/api/scenes/timeline")) == {
        "2019-05": {"L1": 1},
        "2020-03": {"L2C": 1},
        "2020-09": {"L2C": 1},
        "2021-01": {"L1": 1},
        "2021-04": {"L2D": 1},
        "2022-01": {"L1": 1},
    }
    assert [m["month"] for m in body["months"]] == sorted(m["month"] for m in body["months"])


def test_timeline_ignores_dates_but_applies_other_filters(client):
    everything = _months(client.get("/api/scenes/timeline"))
    assert _months(client.get("/api/scenes/timeline?date_from=2021-01-01")) == everything
    assert _months(client.get("/api/scenes/timeline?level=L2C")) == {
        "2020-03": {"L2C": 1},
        "2020-09": {"L2C": 1},
    }
    reachable = _months(client.get("/api/scenes/timeline?reachability=reachable"))
    assert "2020-09" not in reachable  # E is only on the offline NAS
    assert "2021-01" in reachable  # A also has a copy on the PC


# -- info ----------------------------------------------------------------------------------


def test_info(client, env):
    from orbis import __version__

    body = client.get("/api/info").json()
    assert body["version"] == __version__
    assert body["license"] == "Apache-2.0"
    assert body["author"] == "Gaetano Settembre"
    assert f"## {__version__}" in body["changelog"]
    assert "Gaetano Settembre" in body["notice"] and body["contributors"]
    system = body["system"]
    assert system["scenes"] == 6 and system["sources"] == 2 and system["files"] == 7
    assert system["index_bytes"] > 0
    assert system["data_dir"] == str(env["tmp"] / "appdata")
    assert body["update_check"] is True
    assert client.get("/api/health").json()["update_check"] is True


# -- storage -------------------------------------------------------------------------------


def test_storage(client, env):
    import sqlite3

    db = sqlite3.connect(env["tmp"] / "appdata" / "index.sqlite3")
    sizes = dict(db.execute("SELECT path, size FROM locations").fetchall())
    a_sizes = [
        r[0]
        for r in db.execute(
            "SELECT l.size FROM locations l JOIN scenes s ON s.id = l.scene_id"
            " WHERE s.product_id = ?",
            (A,),
        )
    ]
    db.close()

    body = client.get("/api/storage").json()
    assert body["files"] == 7 and body["bytes"] == sum(sizes.values())
    assert sum(r["bytes"] for r in body["by_level"]) == body["bytes"]
    assert [r["bytes"] for r in body["by_level"]] == sorted(
        (r["bytes"] for r in body["by_level"]), reverse=True
    )
    assert {(r["mission"], r["level"]) for r in body["by_level"]} >= {("PRISMA", "L1")}
    assert body["duplicates"] == {
        "products": 1,
        "extra_copies": 1,
        "reclaimable_bytes": sum(a_sizes) - max(a_sizes),
    }
    by_name = {s["name"]: s for s in client.get("/api/sources").json()}
    assert by_name["PC"]["n_bytes"] + by_name["NAS"]["n_bytes"] == body["bytes"]
