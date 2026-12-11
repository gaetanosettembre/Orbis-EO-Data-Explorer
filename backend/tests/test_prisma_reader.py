import zipfile
from datetime import UTC, datetime

import pytest
from shapely.geometry import Point, shape

from orbis.models import GeometrySource
from orbis.readers import ReadContext, ReaderError
from orbis.readers.prisma import PrismaReader
from prisma_fixtures import prisma_name, write_corrupt, write_prisma_he5, zip_file

reader = PrismaReader()


@pytest.mark.parametrize("level", ["L1", "L2B", "L2C", "L2D"])
def test_footprint_from_geolocation_grid(tmp_path, level):
    path = write_prisma_he5(tmp_path / f"{prisma_name(level)}.he5", level)
    rec = reader.read_metadata(path, ReadContext())
    assert rec.product_id == prisma_name(level)
    assert rec.product_level == level
    assert rec.mission == "PRISMA"
    assert rec.geometry_source == GeometrySource.FOOTPRINT
    poly = shape(rec.geometry)
    assert poly.contains(Point(-79.81, 21.83))  # the HCO grid, not the PCO decoy at (10, 10)
    assert rec.bbox is not None and rec.bbox[0] < -79.81 < rec.bbox[2]
    assert rec.properties["prisma:geolocation_grid"].startswith(f"PRS_{level}_HCO/")


def test_attributes_and_times(tmp_path):
    path = write_prisma_he5(tmp_path / f"{prisma_name('L2D')}.he5", "L2D")
    rec = reader.read_metadata(path, ReadContext())
    # Attribute times (microseconds) take precedence over the filename.
    assert rec.datetime_start == datetime(2021, 1, 7, 16, 3, 9, 159999, tzinfo=UTC)
    assert rec.datetime_end == datetime(2021, 1, 7, 16, 3, 13, 465690, tzinfo=UTC)
    props = rec.properties
    assert props["prisma:Processor_Version"] == "4.5-0"
    assert props["prisma:Image_ID"] == 16926
    assert props["proj:epsg"] == 32617
    assert props["view:sun_azimuth"] == pytest.approx(154.18, abs=1e-3)
    assert props["view:sun_elevation"] == pytest.approx(90 - 48.45, abs=1e-3)
    assert "prisma:List_Cw_Vnir" not in props  # array attributes are not copied
    assert "prisma:level_mismatch" not in props


def test_cloud_cover_prefers_cloudy_pixels_percentage(tmp_path):
    path = write_prisma_he5(tmp_path / f"{prisma_name('L2C')}.he5", "L2C", cloudy_pct=3.5)
    rec = reader.read_metadata(path, ReadContext())
    assert rec.cloud_cover == pytest.approx(3.5)
    assert rec.properties["prisma:cloud_cover_source"] == "Cloudy_pixels_percentage"


def test_cloud_cover_falls_back_to_l1_quality(tmp_path):
    path = write_prisma_he5(tmp_path / f"{prisma_name('L1')}.he5", "L1", l1_cc_pct=14.7)
    rec = reader.read_metadata(path, ReadContext())
    assert rec.cloud_cover == pytest.approx(14.7, abs=1e-4)
    assert rec.properties["prisma:cloud_cover_source"] == "L1_Quality_CCPerc"


def test_cloud_cover_unknown_is_none(tmp_path):
    path = write_prisma_he5(
        tmp_path / f"{prisma_name('L2C')}.he5", "L2C", cloudy_pct=None, l1_cc_pct=None
    )
    assert reader.read_metadata(path, ReadContext()).cloud_cover is None


def test_out_of_range_cloud_cover_is_ignored(tmp_path):
    path = write_prisma_he5(
        tmp_path / f"{prisma_name('L2C')}.he5", "L2C", cloudy_pct=-1.0, l1_cc_pct=250.0
    )
    assert reader.read_metadata(path, ReadContext()).cloud_cover is None


def test_fallback_to_corner_bbox(tmp_path):
    path = write_prisma_he5(
        tmp_path / f"{prisma_name('L2C')}.he5", "L2C", with_geolocation=False, with_corners=True
    )
    rec = reader.read_metadata(path, ReadContext())
    assert rec.geometry_source == GeometrySource.BBOX
    assert shape(rec.geometry).contains(Point(-79.81, 21.83))


def test_no_geometry_at_all(tmp_path):
    path = write_prisma_he5(
        tmp_path / f"{prisma_name('L1')}.he5", "L1", with_geolocation=False, with_corners=False
    )
    rec = reader.read_metadata(path, ReadContext())
    assert rec.geometry_source == GeometrySource.NONE
    assert rec.geometry is None and rec.bbox is None
    assert rec.datetime_start is not None  # still useful in the list


def test_level_mismatch_is_flagged(tmp_path):
    path = write_prisma_he5(
        tmp_path / f"{prisma_name('L2C')}.he5", "L2C", processing_level_attr="2D"
    )
    rec = reader.read_metadata(path, ReadContext())
    assert rec.product_level == "L2C"  # filename wins
    assert "prisma:level_mismatch" in rec.properties


@pytest.mark.parametrize("compression", [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
@pytest.mark.parametrize("use_cache", [True, False])
def test_zip_variants(tmp_path, cache_dir, compression, use_cache):
    name = prisma_name("L2C")
    he5 = write_prisma_he5(tmp_path / "build" / f"{name}.he5", "L2C")
    zpath = zip_file(he5, tmp_path / "src" / f"{name}.zip", compression=compression)
    before = sorted(p.name for p in zpath.parent.iterdir())
    rec = reader.read_metadata(zpath, ReadContext(cache_dir=cache_dir if use_cache else None))
    assert rec.geometry_source == GeometrySource.FOOTPRINT
    assert rec.product_id == name
    # Read-only: nothing extracted next to the source; cache cleaned up.
    assert sorted(p.name for p in zpath.parent.iterdir()) == before
    if cache_dir.exists():
        assert list(cache_dir.rglob("*")) == []


def test_zip_member_in_subfolder_with_other_files(tmp_path, cache_dir):
    name = prisma_name("L1")
    he5 = write_prisma_he5(tmp_path / "build" / f"{name}.he5", "L1")
    zpath = tmp_path / f"{name}.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("README.txt", "hello")
        zf.write(he5, arcname=f"{name}/{name}.he5")
    rec = reader.read_metadata(zpath, ReadContext(cache_dir=cache_dir))
    assert rec.geometry_source == GeometrySource.FOOTPRINT


def test_zip_without_he5_raises(tmp_path):
    zpath = tmp_path / f"{prisma_name('L1')}.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("readme.txt", "nothing here")
    with pytest.raises(ReaderError, match="no HDF5 member"):
        reader.read_metadata(zpath, ReadContext())


def test_not_a_zip_raises(tmp_path):
    zpath = tmp_path / f"{prisma_name('L1')}.zip"
    zpath.write_bytes(b"PK\x03\x04 broken")
    with pytest.raises(ReaderError):
        reader.read_metadata(zpath, ReadContext())


def test_corrupt_he5_raises(tmp_path):
    path = write_corrupt(tmp_path / f"{prisma_name('L1')}.he5")
    with pytest.raises(ReaderError):
        reader.read_metadata(path, ReadContext())


def test_corrupt_he5_inside_zip_raises_and_cleans_cache(tmp_path, cache_dir):
    bad = write_corrupt(tmp_path / "build" / f"{prisma_name('L1')}.he5")
    zpath = zip_file(bad, tmp_path / f"{prisma_name('L1')}.zip")
    with pytest.raises(ReaderError):
        reader.read_metadata(zpath, ReadContext(cache_dir=cache_dir))
    assert list(cache_dir.rglob("*")) == []
