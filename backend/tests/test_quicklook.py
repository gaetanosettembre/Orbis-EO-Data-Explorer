from __future__ import annotations

import json
import struct
import zlib

import numpy as np
import pytest

from conftest import snapshot_tree
from orbis import quicklook
from orbis.models import Quicklook
from orbis.readers import ReadContext, get_reader
from orbis.scanner import Scanner
from orbis.store import add_source, remove_source
from prisma_fixtures import band_index, prisma_name, write_prisma_he5, zip_file


def decode_png(data: bytes) -> tuple[int, int, int, np.ndarray]:
    """Minimal decoder for the PNGs we write (8-bit, filter 0): width, height, channels, pixels."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat, header = 8, b"", None
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        kind, body = data[pos + 4 : pos + 8], data[pos + 8 : pos + 8 + length]
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat += body
        pos += 12 + length
    assert header is not None
    width, height, depth, color_type = header[:4]
    assert depth == 8
    channels = {2: 3, 6: 4}[color_type]
    raw = np.frombuffer(zlib.decompress(idat), dtype="uint8").reshape(height, -1)
    assert (raw[:, 0] == 0).all()
    return width, height, channels, raw[:, 1:].reshape(height, width, channels)


# -- core helpers --------------------------------------------------------------------------


def test_stretch_uses_valid_pixels_only():
    band = np.array([[0, 10, 20], [30, 40, 50000]], dtype="uint16")
    valid = np.array([[False, True, True], [True, True, False]])
    out = quicklook.stretch(band, valid)
    assert out.dtype == np.uint8
    assert out[0, 0] == 0 and out[1, 2] == 0  # invalid pixels are black
    assert out[0, 1] < out[0, 2] < out[1, 0] < out[1, 1]  # order kept on valid pixels
    assert quicklook.stretch(np.ones((2, 2)), np.zeros((2, 2), bool)).max() == 0


def test_downsample_keeps_corners_and_limits_size():
    ql = Quicklook(
        rgb=np.full((2000, 1000, 3), 7, "uint8"),
        alpha=np.ones((2000, 1000), bool),
        corners=((0, 1), (1, 1), (1, 0), (0, 0)),
    )
    small = quicklook.downsample(ql, max_size=768)
    assert max(small.rgb.shape[:2]) <= 768
    assert small.rgb.shape[:2] == small.alpha.shape
    assert (small.rgb == 7).all() and small.corners == ql.corners


@pytest.mark.parametrize("with_alpha", [False, True])
def test_png_roundtrip(with_alpha):
    rgb = np.random.default_rng(1).integers(0, 255, (5, 7, 3), dtype="uint8")
    alpha = np.eye(5, 7, dtype=bool) if with_alpha else None
    width, height, channels, px = decode_png(quicklook.encode_png(rgb, alpha))
    assert (width, height) == (7, 5)
    assert channels == (4 if with_alpha else 3)
    assert (px[..., :3] == rgb).all()
    if with_alpha:
        assert ((px[..., 3] == 255) == alpha).all()


# -- PRISMA reader ---------------------------------------------------------------------------


@pytest.mark.parametrize("level", ["L1", "L2C", "L2D"])
def test_prisma_quicklook_uses_true_colour_bands(tmp_path, level):
    path = write_prisma_he5(tmp_path / f"{prisma_name(level)}.he5", level=level)
    record = get_reader("prisma").read_metadata(path, ReadContext(quicklook=True))
    ql = record.quicklook
    assert ql is not None and ql.rgb.shape == (20, 20, 3) and ql.alpha.shape == (20, 20)
    assert not ql.alpha[0].any() and ql.alpha[5, 5]  # zero border is no-data
    # Bands are picked by wavelength, whatever their position in the cube.
    nm = record.properties["prisma:quicklook_bands_nm"]
    assert [abs(a - b) < 6 for a, b in zip(nm, (650, 560, 480), strict=True)] == [True] * 3
    assert band_index(650) < band_index(560) < band_index(480)  # stored red to blue
    # Corners follow the geolocation grid: top-left is grid[0, 0].
    lon0, lat0 = ql.corners[0]
    footprint = record.geometry["coordinates"][0]
    assert min(abs(lon0 - x) + abs(lat0 - y) for x, y in footprint) < 1e-4


def test_no_quicklook_unless_asked(tmp_path):
    path = write_prisma_he5(tmp_path / f"{prisma_name()}.he5")
    assert get_reader("prisma").read_metadata(path, ReadContext()).quicklook is None


@pytest.mark.parametrize(
    "kwargs", [{"with_cube": False}, {"with_wavelengths": False}, {"with_geolocation": False}]
)
def test_missing_parts_mean_no_quicklook_but_metadata_still_read(tmp_path, kwargs):
    path = write_prisma_he5(tmp_path / f"{prisma_name('L2D')}.he5", level="L2D", **kwargs)
    record = get_reader("prisma").read_metadata(path, ReadContext(quicklook=True))
    assert record.quicklook is None
    assert record.datetime_start is not None


# -- scanner ---------------------------------------------------------------------------------


def _scene(conn, product_id):
    return conn.execute(
        "SELECT id, quicklook, quicklook_corners FROM scenes WHERE product_id = ?", (product_id,)
    ).fetchone()


def test_scan_writes_quicklooks_outside_the_source(tmp_path, conn, cache_dir):
    src_dir = tmp_path / "src"
    he5 = write_prisma_he5(src_dir / f"{prisma_name('L2D')}.he5", level="L2D")
    zip_file(
        write_prisma_he5(tmp_path / "tmp" / f"{prisma_name('L1')}.he5"),
        src_dir / f"{prisma_name('L1')}.zip",
    )
    before = snapshot_tree(src_dir)
    ql_dir = tmp_path / "appdata" / "quicklooks"
    Scanner(conn, cache_dir=cache_dir, quicklook_dir=ql_dir).scan_source(
        add_source(conn, "PC", str(src_dir))
    )
    assert snapshot_tree(src_dir) == before  # read-only
    for pid in (prisma_name("L2D"), prisma_name("L1")):
        row = _scene(conn, pid)
        assert row["quicklook"] == f"{pid}.png"
        assert len(json.loads(row["quicklook_corners"])) == 4
        width, height, channels, _ = decode_png((ql_dir / row["quicklook"]).read_bytes())
        assert (width, height, channels) == (20, 20, 4)
    assert he5.exists()


def test_existing_index_gets_quicklooks_once(tmp_path, conn, cache_dir):
    src_dir = tmp_path / "src"
    write_prisma_he5(src_dir / f"{prisma_name('L2C')}.he5", level="L2C")
    no_cube = prisma_name("L2D", start="20220101000000", stop="20220101000004")
    write_prisma_he5(src_dir / f"{no_cube}.he5", level="L2D", with_cube=False)
    src = add_source(conn, "PC", str(src_dir))
    Scanner(conn, cache_dir=cache_dir).scan_source(src)  # as before quicklooks existed
    assert _scene(conn, prisma_name("L2C"))["quicklook"] is None

    ql_dir = tmp_path / "appdata" / "quicklooks"
    first = Scanner(conn, cache_dir=cache_dir, quicklook_dir=ql_dir).scan_source(src)
    assert first.indexed == 2 and first.skipped == 0  # both re-read once
    assert _scene(conn, prisma_name("L2C"))["quicklook"].endswith(".png")
    assert _scene(conn, no_cube)["quicklook"] == ""  # tried, none available

    second = Scanner(conn, cache_dir=cache_dir, quicklook_dir=ql_dir).scan_source(src)
    assert second.indexed == 0 and second.skipped == 2  # no endless re-reading


def test_quicklooks_of_removed_scenes_are_deleted(tmp_path, conn, cache_dir):
    ql_dir = tmp_path / "appdata" / "quicklooks"
    a = add_source(conn, "A", str(tmp_path / "a"))
    b = add_source(conn, "B", str(tmp_path / "b"))
    write_prisma_he5(tmp_path / "a" / f"{prisma_name('L2C')}.he5", level="L2C")
    write_prisma_he5(tmp_path / "b" / f"{prisma_name('L2D')}.he5", level="L2D")
    scanner = Scanner(conn, cache_dir=cache_dir, quicklook_dir=ql_dir)
    scanner.scan_source(a)
    scanner.scan_source(b)
    assert len(list(ql_dir.glob("*.png"))) == 2
    remove_source(conn, b.id)
    scanner.scan_source(a)
    assert [f.name for f in ql_dir.glob("*.png")] == [f"{prisma_name('L2C')}.png"]


# -- API -------------------------------------------------------------------------------------


def test_api_serves_quicklook(tmp_path):
    from fastapi.testclient import TestClient

    from orbis.api.app import create_app
    from orbis.config import Settings
    from orbis.db import connect

    settings = Settings(data_dir=tmp_path / "appdata")
    src_dir = tmp_path / "src"
    write_prisma_he5(src_dir / f"{prisma_name('L2D')}.he5", level="L2D")
    write_prisma_he5(src_dir / f"{prisma_name('L1')}.he5", level="L1", with_cube=False)
    conn = connect(settings.db_path)
    Scanner(conn, cache_dir=settings.cache_dir, quicklook_dir=settings.quicklook_dir).scan_source(
        add_source(conn, "PC", str(src_dir))
    )
    with_ql, without_ql = (_scene(conn, prisma_name(lv))["id"] for lv in ("L2D", "L1"))
    conn.close()

    with TestClient(create_app(settings, static_dir=None)) as c:
        detail = c.get(f"/api/scenes/{with_ql}").json()
        assert detail["quicklook_url"] == f"/api/scenes/{with_ql}/quicklook"
        assert len(detail["quicklook_corners"]) == 4
        png = c.get(detail["quicklook_url"])
        assert png.status_code == 200 and png.headers["content-type"] == "image/png"
        assert png.content.startswith(b"\x89PNG")

        none = c.get(f"/api/scenes/{without_ql}").json()
        assert none["quicklook_url"] is None and none["quicklook_corners"] is None
        assert c.get(f"/api/scenes/{without_ql}/quicklook").status_code == 404
        assert c.get("/api/scenes/99999/quicklook").status_code == 404
