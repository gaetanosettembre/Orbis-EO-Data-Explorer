from datetime import UTC, datetime
from pathlib import Path

import pytest

from orbis.readers import reader_for
from orbis.readers.prisma import PrismaReader

reader = PrismaReader()


@pytest.mark.parametrize(
    ("name", "level", "processing"),
    [
        ("PRS_L1_STD_OFFL_20210107160309_20210107160313_0001.he5", "L1", "STD_OFFL"),
        ("PRS_L2B_STD_20200311190810_20200311190814_0001.he5", "L2B", "STD"),
        ("PRS_L2C_STD_20200311190810_20200311190814_0001.he5", "L2C", "STD"),
        ("PRS_L2D_STD_20210107160309_20210107160313_0001.zip", "L2D", "STD"),
        ("PRS_L2D_STD_20210107160309_20210107160313_0001.HE5", "L2D", "STD"),
        ("prs_l2c_std_20200311190810_20200311190814_0001.ZIP", "L2C", "STD"),
        ("PRS_L1_STD_OFFL_20210107160309_20210107160313_0002.he5", "L1", "STD_OFFL"),
        ("PRS_L0__EO_OFFL_20210107160309_20210107160313_0001.he5", "L0", "EO_OFFL"),
    ],
)
def test_valid_names(name, level, processing):
    path = Path("some/dir") / name
    assert reader.can_handle(path)
    info = reader.parse_filename(path)
    assert info.mission == "PRISMA"
    assert info.product_level == level
    assert info.processing == processing
    assert info.product_id == Path(name).stem.upper()
    assert info.datetime_start.tzinfo is UTC


def test_times_are_parsed_as_utc():
    info = reader.parse_filename(Path("PRS_L1_STD_OFFL_20210107160309_20210107160313_0001.he5"))
    assert info.datetime_start == datetime(2021, 1, 7, 16, 3, 9, tzinfo=UTC)
    assert info.datetime_end == datetime(2021, 1, 7, 16, 3, 13, tzinfo=UTC)


@pytest.mark.parametrize(
    "name",
    [
        "PRS_L2C_STD_20200311190810_20200311190814_0001.he5.aux.xml",  # sidecar
        "PRS_L2C_STD_20200311190810_20200311190814_0001_HCO_FULL.tif",  # derived product
        "PRS_L2C_STD_20200311190810_20200311190814_0001_HCO_FULL.he5",  # derived, extra suffix
        "copy_of_PRS_L2C_STD_20200311190810_20200311190814_0001.he5",  # prefix
        "PRS_L2C_STD_20201311190810_20200311190814_0001.he5",  # month 13
        "PRS_L2C_STD_2020031119081_20200311190814_0001.he5",  # 13 digits
        "PRS_L2C_STD_20200311190810_20200311190814.he5",  # no counter
        "PRS_L2C_20200311190810_20200311190814_0001.he5",  # no processing
        "PRS_LX_STD_20200311190810_20200311190814_0001.he5",  # bad level
        "ENMAP01-____L2A-DT0000001_20220101T000000Z_001_V010110_20220101T000000Z.zip",
        "ASTMG173.csv",
    ],
)
def test_rejected_names(name):
    assert not reader.can_handle(Path(name))
    with pytest.raises(ValueError):
        reader.parse_filename(Path(name))


@pytest.mark.parametrize(
    "name",
    [
        "PRS_L2C_STD_20200311190810_20200311190814_0001.tif",
        "PRS_L2C_STD_20200311190810_20200311190814_0001.h5",
        "PRS_L1_STD_OFFL_20210107160309_20210107160313_0001",
    ],
)
def test_valid_stem_with_unsupported_extension_is_not_handled(name):
    # parse_filename only looks at the stem; can_handle also checks the extension.
    assert not reader.can_handle(Path(name))


def test_registry_finds_prisma():
    r = reader_for(Path("PRS_L2C_STD_20200311190810_20200311190814_0001.he5"))
    assert r is not None and r.name == "prisma"
    assert reader_for(Path("notes.txt")) is None
