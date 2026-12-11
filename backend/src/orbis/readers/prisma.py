"""PRISMA (ASI) reader for original ``.he5`` products, loose or zipped.

The HDF5 layout used here was verified on real L1/L2C/L2D files; see
``docs/prisma-structure.md``.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, ClassVar

import h5py
import numpy as np

from orbis.geometry import GeometryError, bbox_of, footprint_from_grid, polygon_from_corners
from orbis.hdf5io import ContainerError, open_hdf5, scalar_attr
from orbis.models import FilenameInfo, GeometrySource, SceneRecord
from orbis.readers.base import ReadContext, ReaderError
from orbis.readers.registry import register

log = logging.getLogger(__name__)

# PRS_L1_STD_OFFL_20210107160309_20210107160313_0001 / PRS_L2C_STD_2020..._0001
FILENAME_RE = re.compile(
    r"""
    ^PRS_
    (?P<level>L[0-9][A-Z]?)_+                  # L0, L1, L2B, L2C, L2D ...
    (?P<processing>[A-Z]{2,5}(?:_[A-Z]{2,5})?)_ # STD, STD_OFFL, ...
    (?P<start>\d{14})_
    (?P<stop>\d{14})_
    (?P<version>\d{4})$
    """,
    re.IGNORECASE | re.VERBOSE,
)
EXTENSIONS = (".he5", ".zip")

# (latitude, longitude) dataset names in "Geolocation Fields", in order of preference.
GEOLOCATION_PAIRS = (
    ("Latitude_VNIR", "Longitude_VNIR"),  # L1
    ("Latitude", "Longitude"),  # L2B/L2C/L2D
    ("Latitude_SWIR", "Longitude_SWIR"),
)
# Read whole compressed arrays up to this many elements (a chunked array is decompressed
# per chunk anyway; reading it once avoids repeated decompression, e.g. through a zip).
FULL_READ_MAX_ELEMENTS = 8_000_000

# Global attributes copied into ``properties`` (as "prisma:<name>") when present.
PROPERTY_ATTRS = (
    "Product_Name",
    "Product_ID",
    "Processing_Level",
    "Processor_Name",
    "Processor_Version",
    "L1_Processor_Version",
    "Processing_Time",
    "Processing_Station",
    "Acquisition_Station",
    "Acquisition_Size",
    "Acquisition_Type",
    "Acquisition_Purpose",
    "Frame_Type",
    "Image_ID",
    "Num_Frames",
    "Exit_Code",
    "Sun_azimuth_angle",
    "Sun_zenith_angle",
    "L1_Quality_CCPerc",
    "L1_Quality_info",
    "Cloudy_pixels_percentage",
    "Sea_pixels_percentage",
    "L2b_Quality_flags",
    "L2c_Quality_flags",
    "L2d_Quality_flags",
    "VNIR_Corrupted_Frame_Percentage",
    "SWIR_Corrupted_Frame_Percentage",
    "PAN_Corrupted_Frame_Percentage",
    "Epsg_Code",
    "Projection_Name",
    "Projection_Id",
    "Reference_Ellipsoid",
    "DEM_info",
    "GCP_info",
    "Atmo_RTM_info",
    "Atmo_profile_info",
    "Product_center_lat",
    "Product_center_long",
)
CORNERS = ("UL", "UR", "LR", "LL")


def _parse_ts(value: str) -> datetime:
    return datetime.strptime(value, "%Y%m%d%H%M%S").replace(tzinfo=UTC)


def _parse_iso(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _as_float(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        f = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return f if np.isfinite(f) else None


@register
class PrismaReader:
    name: ClassVar[str] = "prisma"
    mission: ClassVar[str] = "PRISMA"

    def can_handle(self, path: Path) -> bool:
        if path.suffix.lower() not in EXTENSIONS:
            return False
        try:
            self.parse_filename(path)
        except ValueError:
            return False
        return True

    def parse_filename(self, path: Path) -> FilenameInfo:
        stem = Path(path).stem
        match = FILENAME_RE.match(stem)
        if not match:
            raise ValueError(f"not a PRISMA product filename: {path.name}")
        start, stop = _parse_ts(match["start"]), _parse_ts(match["stop"])
        return FilenameInfo(
            product_id=stem.upper(),
            mission=self.mission,
            product_level=match["level"].upper(),
            processing=match["processing"].upper(),
            datetime_start=start,
            datetime_end=stop,
        )

    def read_metadata(self, path: Path, ctx: ReadContext) -> SceneRecord:
        info = self.parse_filename(path)
        record = SceneRecord.from_filename(info, platform="PRISMA")
        try:
            with open_hdf5(path, ctx.cache_dir) as h5:
                self._read_attributes(h5, record)
                self._read_geometry(h5, record)
        except (ContainerError, OSError, KeyError, ValueError, RuntimeError) as exc:
            raise ReaderError(f"{type(exc).__name__}: {exc}") from exc
        return record

    # -- attributes ---------------------------------------------------------------------

    def _read_attributes(self, h5: h5py.File, record: SceneRecord) -> None:
        props: dict[str, Any] = {}
        for name in PROPERTY_ATTRS:
            value = scalar_attr(h5, name)
            if value is not None and value != "":
                props[f"prisma:{name}"] = value
        hdfeos_info = h5.get("HDFEOS INFORMATION")
        if hdfeos_info is not None:
            version = scalar_attr(hdfeos_info, "HDFEOSVersion")
            if version:
                props["prisma:HDFEOSVersion"] = version

        start = _parse_iso(scalar_attr(h5, "Product_StartTime"))
        stop = _parse_iso(scalar_attr(h5, "Product_StopTime"))
        if start:
            record.datetime_start = start
        if stop:
            record.datetime_end = stop

        level_attr = scalar_attr(h5, "Processing_Level")
        if level_attr is not None and f"L{level_attr}".upper() != (record.product_level or ""):
            props["prisma:level_mismatch"] = f"filename {record.product_level}, file L{level_attr}"
            log.warning(
                "processing level in file differs from filename",
                extra={"product_id": record.product_id, "file_level": level_attr},
            )

        sun_az = _as_float(scalar_attr(h5, "Sun_azimuth_angle"))
        sun_zen = _as_float(scalar_attr(h5, "Sun_zenith_angle"))
        if sun_az is not None:
            props["view:sun_azimuth"] = sun_az
        if sun_zen is not None:
            props["view:sun_elevation"] = 90.0 - sun_zen
        epsg = scalar_attr(h5, "Epsg_Code")
        if isinstance(epsg, int) and epsg > 0:
            props["proj:epsg"] = epsg

        for attr in ("Cloudy_pixels_percentage", "L1_Quality_CCPerc"):
            cc = _as_float(scalar_attr(h5, attr))
            if cc is not None and 0.0 <= cc <= 100.0:
                record.cloud_cover = cc
                props["prisma:cloud_cover_source"] = attr
                break

        record.properties.update(props)

    # -- geometry -----------------------------------------------------------------------

    def _read_geometry(self, h5: h5py.File, record: SceneRecord) -> None:
        try:
            grid = self._find_geolocation(h5)
            if grid is not None:
                lat_ds, lon_ds, label = grid
                record.geometry = footprint_from_grid(_edges(lat_ds), _edges(lon_ds))
                record.geometry_source = GeometrySource.FOOTPRINT
                record.properties["prisma:geolocation_grid"] = label
        except (GeometryError, ValueError, OSError) as exc:
            log.warning(
                "footprint from geolocation grid failed, trying corners",
                extra={"product_id": record.product_id, "error": str(exc)},
            )
            record.geometry = None

        if record.geometry is None:
            corners = []
            for c in CORNERS:
                lat = _as_float(scalar_attr(h5, f"Product_{c}corner_lat"))
                lon = _as_float(scalar_attr(h5, f"Product_{c}corner_long"))
                if lat is not None and lon is not None:
                    corners.append((lon, lat))
            if len(corners) >= 3:
                try:
                    record.geometry = polygon_from_corners(corners)
                    record.geometry_source = GeometrySource.BBOX
                except GeometryError as exc:
                    log.warning(
                        "corner polygon failed",
                        extra={"product_id": record.product_id, "error": str(exc)},
                    )

        if record.geometry is not None:
            record.bbox = bbox_of(record.geometry)
        else:
            record.geometry_source = GeometrySource.NONE

    @staticmethod
    def _find_geolocation(h5: h5py.File) -> tuple[h5py.Dataset, h5py.Dataset, str] | None:
        swaths = h5.get("HDFEOS/SWATHS")
        if not isinstance(swaths, h5py.Group):
            return None
        names = sorted(swaths.keys(), key=lambda n: (not n.upper().endswith("_HCO"), n))
        for swath in names:
            geo = (
                swaths[swath].get("Geolocation Fields")
                if isinstance(swaths[swath], h5py.Group)
                else None
            )
            if not isinstance(geo, h5py.Group):
                continue
            for lat_name, lon_name in GEOLOCATION_PAIRS:
                lat, lon = geo.get(lat_name), geo.get(lon_name)
                if (
                    isinstance(lat, h5py.Dataset)
                    and isinstance(lon, h5py.Dataset)
                    and lat.ndim == 2
                    and lat.shape == lon.shape
                    and min(lat.shape) >= 2
                ):
                    return lat, lon, f"{swath}/{lat_name}"
        return None


def _edges(ds: h5py.Dataset) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(top, right, bottom, left) edges of a 2-D dataset, reading as little as possible."""
    if ds.chunks is not None and ds.size <= FULL_READ_MAX_ELEMENTS:
        a = ds[()]
        return a[0, :], a[:, -1], a[-1, :], a[:, 0]
    return ds[0, :], ds[:, -1], ds[-1, :], ds[:, 0]
