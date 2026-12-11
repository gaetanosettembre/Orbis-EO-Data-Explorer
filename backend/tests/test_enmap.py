from __future__ import annotations

import zipfile

import pytest

import orbis.scanner as scanner_module
from conftest import snapshot_tree
from enmap_fixtures import enmap_name, write_enmap_product, zip_product
from orbis.readers import ReadContext, get_reader, reader_for, reader_for_zip
from orbis.scanner import Scanner
from orbis.store import add_source


@pytest.fixture
def reader():
    return get_reader("enmap")


# -- recognition -----------------------------------------------------------------------------


def test_recognised_by_name_or_by_zip_content(tmp_path, reader):
    meta = write_enmap_product(tmp_path / "unpacked")
    assert reader_for(meta) is reader  # unpacked: the metadata file
    assert reader_for(meta.with_name(meta.name.replace("METADATA", "HISTORY"))) is None
    assert reader_for(tmp_path / f"{enmap_name()}.zip") is reader  # zip with product name
    assert reader_for(tmp_path / "Tyrol_Austria_L2A.zip") is None  # renamed zip: by content
    renamed = zip_product(meta, tmp_path / "Tyrol_Austria_L2A.zip")
    with zipfile.ZipFile(renamed) as zf:
        assert reader_for_zip(zf.namelist()) is reader
    assert reader_for_zip(["photos/a.jpg", "readme.txt"]) is None


def test_product_id_from_inside_a_renamed_zip(tmp_path, reader):
    renamed = zip_product(write_enmap_product(tmp_path / "p", "L1B"), tmp_path / "x.zip")
    info = reader.parse_filename(renamed)
    assert info.product_id == enmap_name("L1B").upper()
    assert info.product_level == "L1B"
    assert info.extra["enmap:tile_id"] == 28


# -- metadata ------------------------------------------------------------------------------


@pytest.mark.parametrize("packed", [False, True])
@pytest.mark.parametrize("level", ["L1B", "L1C", "L2A"])
def test_metadata(tmp_path, reader, level, packed):
    path = write_enmap_product(tmp_path / "p", level)
    if packed:
        path = zip_product(path, tmp_path / "delivery.zip")
    r = reader.read_metadata(path, ReadContext())
    assert r.mission == "EnMAP" and r.platform == "EnMAP" and r.instrument == "HSI"
    assert r.product_id == enmap_name(level).upper() and r.product_level == level
    assert r.datetime_start.isoformat() == "2022-06-12T10:57:35.160668+00:00"
    assert r.datetime_end.isoformat() == "2022-06-12T10:57:39.695369+00:00"
    assert r.cloud_cover == 3
    assert r.geometry_source == "bbox"
    w, s, e, n = r.bbox
    assert (round(w, 3), round(s, 3), round(e, 3), round(n, 3)) == (10.554, 46.928, 11.059, 47.26)
    assert r.properties["view:sun_elevation"] == pytest.approx(65.76701)
    assert r.properties["enmap:orbit_direction"] == "DESCENDING"
    assert r.quicklook is None  # not asked for


def test_invalid_cloud_cover_is_ignored(tmp_path, reader):
    r = reader.read_metadata(write_enmap_product(tmp_path, cloud=-999), ReadContext())
    assert r.cloud_cover is None


# -- quicklook -------------------------------------------------------------------------------


@pytest.mark.parametrize("packed", [False, True])
def test_quicklook_from_dlr_preview(tmp_path, reader, packed):
    path = write_enmap_product(tmp_path / "p", "L2A")
    if packed:
        path = zip_product(path, tmp_path / "delivery.zip")
    ql = reader.read_metadata(path, ReadContext(quicklook=True)).quicklook
    assert ql is not None and ql.rgb.shape == (24, 30, 3) and ql.alpha.shape == (24, 30)
    assert not ql.alpha[0, 0] and ql.alpha[10, 10]
    assert ql.rgb[5, 0, 0] < ql.rgb[5, -1, 0]  # red ramps left to right: not transposed
    assert ql.corners[0] == (10.5621411, 47.2618804)  # L2A: orthorectified image corners


def test_l1b_quicklook_uses_scene_corners(tmp_path, reader):
    ql = reader.read_metadata(write_enmap_product(tmp_path, "L1B"), ReadContext(quicklook=True))
    assert ql.quicklook.corners[0] == (10.6614318, 47.2604333)


def test_missing_preview_means_no_quicklook(tmp_path, reader):
    meta = write_enmap_product(tmp_path, with_quicklook=False)
    r = reader.read_metadata(meta, ReadContext(quicklook=True))
    assert r.quicklook is None and r.cloud_cover == 3


# -- scanning ------------------------------------------------------------------------------


def test_scan_finds_zipped_renamed_and_unpacked_products(tmp_path, conn, cache_dir):
    src = tmp_path / "src"
    zip_product(write_enmap_product(tmp_path / "a", "L2A"), src / "Tyrol_Austria_L2A.zip")
    write_enmap_product(src / "unpacked", "L1C")
    zip_product(write_enmap_product(tmp_path / "b", "L1B"), src / f"{enmap_name('L1B')}.zip")
    (src / "holiday.zip").write_bytes(b"PK\x05\x06" + b"\0" * 18)  # empty, unrelated zip
    (src / "broken.zip").write_bytes(b"not a zip at all")
    before = snapshot_tree(src)

    result = Scanner(conn, cache_dir=cache_dir, quicklook_dir=tmp_path / "ql").scan_source(
        add_source(conn, "NAS", str(src))
    )
    assert snapshot_tree(src) == before  # read-only
    assert result.indexed == 3 and result.errors == 0
    rows = conn.execute(
        "SELECT s.product_level, l.container, s.quicklook FROM scenes s"
        " JOIN locations l ON l.scene_id = s.id ORDER BY s.product_level"
    ).fetchall()
    assert [(r[0], r[1]) for r in rows] == [("L1B", "zip"), ("L1C", "folder"), ("L2A", "zip")]
    assert all(r[2].endswith(".png") for r in rows)


def test_unrelated_zips_are_not_reopened(tmp_path, conn, cache_dir, monkeypatch):
    src = tmp_path / "src"
    src.mkdir()
    for i in range(3):
        with zipfile.ZipFile(src / f"photos{i}.zip", "w") as zf:
            zf.writestr("a.jpg", b"jpeg")
    source = add_source(conn, "PC", str(src))
    Scanner(conn, cache_dir=cache_dir).scan_source(source)

    opened = []
    real = zipfile.ZipFile

    def counting(*args, **kwargs):
        opened.append(args[0])
        return real(*args, **kwargs)

    monkeypatch.setattr(scanner_module.zipfile, "ZipFile", counting)
    Scanner(conn, cache_dir=cache_dir).scan_source(source)
    assert opened == []  # remembered as "not a product"
    (src / "photos0.zip").write_bytes((src / "photos1.zip").read_bytes() + b"")
    with real(src / "photos0.zip", "a") as zf:
        zf.writestr("b.jpg", b"more")
    Scanner(conn, cache_dir=cache_dir).scan_source(source)
    assert len(opened) == 1  # changed file: looked at again


def test_unreadable_renamed_zip_is_logged_with_a_placeholder(tmp_path, conn, cache_dir):
    src = tmp_path / "src"
    good = zip_product(write_enmap_product(tmp_path / "a"), src / "delivery.zip")
    data = bytearray(good.read_bytes())
    # Corrupt the metadata member's compressed data but keep the zip listing intact.
    start = data.find(b"METADATA.XML") + 200
    data[start : start + 200] = b"\xff" * 200
    good.write_bytes(bytes(data))
    result = Scanner(conn, cache_dir=cache_dir).scan_source(add_source(conn, "PC", str(src)))
    assert result.indexed == 1 and result.errors == 1
    row = conn.execute("SELECT product_id, mission FROM scenes").fetchone()
    assert row["mission"] == "EnMAP" and row["product_id"] == enmap_name().upper()
