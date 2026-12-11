"""PRISMA (ASI) reader for original ``.he5`` products, loose or zipped.

The HDF5 layout used here was verified on real L1/L2C/L2D files; see
``docs/prisma-structure.md``.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, ClassVar

import h5py
import numpy as np

from orbis.geometry import GeometryError, bbox_of, footprint_from_grid, polygon_from_corners
from orbis.hdf5io import ContainerError, open_hdf5, scalar_attr
from orbis.models import FilenameInfo, GeometrySource, Quicklook, SceneRecord
from orbis.quicklook import rgb_from_bands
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

# True-colour quicklook: the VNIR bands closest to these wavelengths (nm), chosen from the
# file's own List_Cw_Vnir. PRISMA stores VNIR bands from long to short wavelength, with a
# few unused (zero) entries first, so band positions are never hard-coded.
RGB_TARGET_NM = (650.0, 560.0, 480.0)
MAX_BAND_DISTANCE_NM = 25.0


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
    provides_quicklook: ClassVar[bool] = True

    def can_handle(self, path: Path) -> bool:
        if path.suffix.lower() not in EXTENSIONS:
            return False
        try:
            self.parse_filename(path)
        except ValueError:
            return False
        return True

    def claims_zip(self, member_names: Sequence[str]) -> bool:
        return False  # PRISMA zips are recognised by their (ASI) file name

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
                grid = self._read_geometry(h5, record)
                if ctx.quicklook and grid is not None:
                    record.quicklook = self._quicklook(h5, record, *grid)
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

    def _read_geometry(
        self, h5: h5py.File, record: SceneRecord
    ) -> tuple[h5py.Dataset, tuple[tuple[float, float], ...]] | None:
        """Fill the footprint; returns the grid's dataset and its corners, if one was used."""
        used: tuple[h5py.Dataset, tuple[tuple[float, float], ...]] | None = None
        try:
            grid = self._find_geolocation(h5)
            if grid is not None:
                lat_ds, lon_ds, label = grid
                lat_e, lon_e = _edges(lat_ds), _edges(lon_ds)
                record.geometry = footprint_from_grid(lat_e, lon_e)
                record.geometry_source = GeometrySource.FOOTPRINT
                record.properties["prisma:geolocation_grid"] = label
                # (lon, lat) of grid[0, 0], grid[0, -1], grid[-1, -1], grid[-1, 0]
                corners = tuple(
                    (float(lon_e[i][j]), float(lat_e[i][j]))
                    for i, j in ((0, 0), (0, -1), (2, -1), (2, 0))
                )
                used = (lat_ds, corners)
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
            used = None
        return used

    # -- quicklook ----------------------------------------------------------------------

    def _quicklook(
        self,
        h5: h5py.File,
        record: SceneRecord,
        lat_ds: h5py.Dataset,
        corners: tuple[tuple[float, float], ...],
    ) -> Quicklook | None:
        """True-colour RGB from the VNIR cube of the swath whose grid gave the footprint."""
        try:
            bands = _rgb_band_indices(h5)
            if bands is None:
                log.info(
                    "no quicklook: VNIR wavelengths unusable",
                    extra={"product_id": record.product_id},
                )
                return None
            cube = lat_ds.parent.parent.get("Data Fields/VNIR_Cube")
            rows, cols = lat_ds.shape
            if (
                not isinstance(cube, h5py.Dataset)
                or cube.ndim != 3
                or (cube.shape[0], cube.shape[2]) != (rows, cols)
                or max(bands) >= cube.shape[1]
            ):
                log.info(
                    "no quicklook: VNIR cube missing or not on the grid",
                    extra={"product_id": record.product_id},
                )
                return None
            order = sorted(set(bands))
            data = cube[:, order, :]  # (rows, n, cols): one read, one decompression
            red, green, blue = (data[:, order.index(b), :] for b in bands)
            valid = (red > 0) & (green > 0) & (blue > 0)
            if not valid.any():
                return None
            record.properties["prisma:quicklook_bands_nm"] = [
                round(float(w), 1) for w in _vnir_wavelengths(h5)[list(bands)]
            ]
            return Quicklook(
                rgb=rgb_from_bands(red, green, blue, valid),
                alpha=valid,
                corners=corners,  # type: ignore[arg-type]
            )
        except (OSError, KeyError, ValueError, RuntimeError, MemoryError) as exc:
            log.warning(
                "quicklook failed", extra={"product_id": record.product_id, "error": str(exc)}
            )
            return None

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


def _vnir_wavelengths(h5: h5py.File) -> np.ndarray:
    return np.asarray(h5.attrs["List_Cw_Vnir"], dtype="float64").ravel()


def _rgb_band_indices(h5: h5py.File) -> tuple[int, int, int] | None:
    """Cube band positions closest to RGB_TARGET_NM, skipping unused (flag 0 / 0 nm) bands."""
    if "List_Cw_Vnir" not in h5.attrs:
        return None
    cw = _vnir_wavelengths(h5)
    usable = np.isfinite(cw) & (cw > 0)
    if "List_Cw_Vnir_Flags" in h5.attrs:
        flags = np.asarray(h5.attrs["List_Cw_Vnir_Flags"]).ravel()
        if flags.shape == cw.shape:
            usable &= flags != 0
    if not usable.any():
        return None
    picked = []
    for target in RGB_TARGET_NM:
        dist = np.where(usable, np.abs(cw - target), np.inf)
        i = int(np.argmin(dist))
        if dist[i] > MAX_BAND_DISTANCE_NM:
            return None
        picked.append(i)
    return picked[0], picked[1], picked[2]


def _edges(ds: h5py.Dataset) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(top, right, bottom, left) edges of a 2-D dataset, reading as little as possible."""
    if ds.chunks is not None and ds.size <= FULL_READ_MAX_ELEMENTS:
        a = ds[()]
        return a[0, :], a[:, -1], a[-1, :], a[:, 0]
    return ds[0, :], ds[:, -1], ds[-1, :], ds[:, 0]
