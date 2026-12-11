"""EnMAP (DLR) reader for original HSI products: L1B, L1C and L2A.

A product is a folder ``ENMAP01-____<level>-DT..._<processed>Z/`` holding
``<name>-METADATA.XML``, the spectral image (BSQ + ENVI header) and ``QL_*.TIF``
quicklooks; it is delivered as a zip (whatever its file name) or found unpacked. Only the
metadata XML and the ready-made RGB quicklook (``QL_VNIR.TIF``) are read, never the cube.
The layout was verified on DLR's public example products; see ``docs/enmap-structure.md``.
"""

from __future__ import annotations

import io
import logging
import re
import zipfile
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, ClassVar
from xml.etree import ElementTree as ET

import numpy as np

from orbis.geometry import GeometryError, bbox_of, polygon_from_corners
from orbis.models import FilenameInfo, GeometrySource, Quicklook, SceneRecord
from orbis.readers.base import ReadContext, ReaderError
from orbis.readers.registry import register

log = logging.getLogger(__name__)

# ENMAP01-____L2A-DT0000001049_20220612T105735Z_028_V010506_20260529T090933Z
NAME_RE = re.compile(
    r"""
    ^ENMAP01-_+
    (?P<level>L[0-9][A-Z])-
    DT(?P<datatake>\d{10})_
    (?P<start>\d{8}T\d{6})Z_
    (?P<tile>\d{3})_
    V(?P<version>\d{6})_
    (?P<processed>\d{8}T\d{6})Z$
    """,
    re.IGNORECASE | re.VERBOSE,
)
METADATA_SUFFIX = "-METADATA.XML"
QUICKLOOK_SUFFIX = "-QL_VNIR.TIF"
MAX_XML_BYTES = 64 * 1024 * 1024  # real files are ~4.4 MB

FRAMES = ("upper_left", "upper_right", "lower_right", "lower_left")  # image corner order


def _product_name(member_or_file: str) -> str | None:
    """Product name from a ``...-METADATA.XML`` path, or None if it is not one."""
    name = PurePosixPath(member_or_file.replace("\\", "/")).name
    if not name.upper().endswith(METADATA_SUFFIX):
        return None
    stem = name[: -len(METADATA_SUFFIX)]
    return stem if NAME_RE.match(stem) else None


def _metadata_member(names: Sequence[str]) -> str | None:
    for n in names:
        if _product_name(n):
            return n
    return None


def _ts(value: str) -> datetime:
    return datetime.strptime(value, "%Y%m%dT%H%M%S").replace(tzinfo=UTC)


def _iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _num(value: str | None) -> float | None:
    try:
        f = float(value) if value is not None else None
    except ValueError:
        return None
    return f if f is not None and np.isfinite(f) else None


def _corners(polygon: ET.Element | None) -> dict[str, tuple[float, float]]:
    """frame name -> (lon, lat) for the points of a <boundingPolygon>."""
    out: dict[str, tuple[float, float]] = {}
    if polygon is None:
        return out
    for point in polygon.findall("point"):
        frame = (point.findtext("frame") or "").strip()
        lat, lon = _num(point.findtext("latitude")), _num(point.findtext("longitude"))
        if frame and lat is not None and lon is not None and frame not in out:
            out[frame] = (lon, lat)
    return out


@register
class EnmapReader:
    name: ClassVar[str] = "enmap"
    mission: ClassVar[str] = "EnMAP"
    provides_quicklook: ClassVar[bool] = True

    def can_handle(self, path: Path) -> bool:
        if _product_name(path.name):
            return True  # unpacked product: its metadata file stands for it
        return path.suffix.lower() == ".zip" and bool(NAME_RE.match(path.stem))

    def claims_zip(self, member_names: Sequence[str]) -> bool:
        return _metadata_member(member_names) is not None

    def parse_filename(self, path: Path) -> FilenameInfo:
        path = Path(path)
        name = _product_name(path.name)
        if name is None and NAME_RE.match(path.stem):
            name = path.stem
        if name is None and path.suffix.lower() == ".zip":
            # Zips are often renamed (e.g. "Tyrol_Austria_L2A.zip"): the product folder
            # inside still carries the name.
            try:
                with zipfile.ZipFile(path) as zf:
                    member = _metadata_member(zf.namelist())
            except (OSError, zipfile.BadZipFile) as exc:
                raise ValueError(f"cannot list {path.name}: {exc}") from exc
            name = _product_name(member) if member else None
        match = NAME_RE.match(name or "")
        if not match:
            raise ValueError(f"not an EnMAP product: {path.name}")
        return FilenameInfo(
            product_id=match.group(0).upper(),
            mission=self.mission,
            product_level=match["level"].upper(),
            datetime_start=_ts(match["start"]),
            extra={
                "enmap:datatake_id": match["datatake"],
                "enmap:tile_id": int(match["tile"]),
                "enmap:processor_version": match["version"],
                "enmap:processing_time": _ts(match["processed"]).isoformat(),
            },
        )

    def read_metadata(self, path: Path, ctx: ReadContext) -> SceneRecord:
        path = Path(path)
        try:
            info = self.parse_filename(path)
            record = SceneRecord.from_filename(info, platform="EnMAP", instrument="HSI")
            if path.suffix.lower() == ".zip":
                with zipfile.ZipFile(path) as zf:
                    member = _metadata_member(zf.namelist())
                    if member is None:
                        raise ReaderError("no EnMAP metadata file in the zip")
                    root = self._parse_xml(zf.read(zf.getinfo(member)))
                    ql_bytes = self._zip_quicklook(zf, member) if ctx.quicklook else None
            else:
                root = self._parse_xml(path.read_bytes())
                ql_path = path.with_name(path.name[: -len(METADATA_SUFFIX)] + QUICKLOOK_SUFFIX)
                ql_bytes = ql_path.read_bytes() if ctx.quicklook and ql_path.is_file() else None
        except ReaderError:
            raise
        except (OSError, zipfile.BadZipFile, ValueError, KeyError, ET.ParseError) as exc:
            raise ReaderError(f"{type(exc).__name__}: {exc}") from exc

        self._fill(record, root)
        if ql_bytes is not None:
            record.quicklook = self._quicklook(record, root, ql_bytes)
        return record

    # -- metadata -----------------------------------------------------------------------

    @staticmethod
    def _parse_xml(data: bytes) -> ET.Element:
        if len(data) > MAX_XML_BYTES:
            raise ReaderError(f"metadata file unexpectedly large ({len(data)} bytes)")
        return ET.fromstring(data)

    def _fill(self, record: SceneRecord, root: ET.Element) -> None:
        props: dict[str, Any] = {}
        level = (root.findtext("base/level") or "").strip().upper()
        if level and level != record.product_level:
            props["enmap:level_mismatch"] = f"name {record.product_level}, metadata {level}"
        start = _iso(root.findtext("base/temporalCoverage/startTime"))
        stop = _iso(root.findtext("base/temporalCoverage/stopTime"))
        record.datetime_start = start or record.datetime_start
        record.datetime_end = stop or record.datetime_end

        cloud = _num(root.findtext("specific/qualityFlag/cloudCover"))
        if cloud is not None and 0 <= cloud <= 100:
            record.cloud_cover = cloud

        for key, xpath in (
            ("enmap:haze_cover", "specific/qualityFlag/hazeCover"),
            ("enmap:cirrus_cover", "specific/qualityFlag/cirrusCover"),
            ("enmap:snow_cover", "specific/qualityFlag/snowCover"),
            ("enmap:water_cover", "specific/qualityFlag/waterCover"),
            ("enmap:orbit_number", "specific/orbitNo"),
        ):
            value = _num(root.findtext(xpath))
            if value is not None:
                props[key] = int(value) if value.is_integer() else value
        for key, xpath in (
            ("enmap:orbit_direction", "specific/orbitDirection"),
            ("enmap:product_type", "specific/productType"),
            ("enmap:revision", "base/revision"),
            ("enmap:correction_type", "processing/correctionType"),
            ("enmap:map_projection", "processing/mapProjection"),
            ("enmap:product_format", "processing/productFormat"),
        ):
            text = (root.findtext(xpath) or "").strip()
            if text and text.upper() != "NA":
                props[key] = text
        sun_el = _num(root.findtext("specific/sunElevationAngle/center"))
        sun_az = _num(root.findtext("specific/sunAzimuthAngle/center"))
        if sun_el is not None:
            props["view:sun_elevation"] = sun_el
        if sun_az is not None:
            props["view:sun_azimuth"] = sun_az
        record.properties.update(props)

        corners = _corners(root.find("base/spatialCoverage/boundingPolygon"))
        if all(f in corners for f in FRAMES):
            try:
                record.geometry = polygon_from_corners([corners[f] for f in FRAMES])
                record.geometry_source = GeometrySource.BBOX
                record.bbox = bbox_of(record.geometry)
            except GeometryError as exc:
                log.warning(
                    "corner polygon failed",
                    extra={"product_id": record.product_id, "error": str(exc)},
                )

    # -- quicklook ----------------------------------------------------------------------

    @staticmethod
    def _zip_quicklook(zf: zipfile.ZipFile, metadata_member: str) -> bytes | None:
        name = metadata_member[: -len(METADATA_SUFFIX)] + QUICKLOOK_SUFFIX
        for info in zf.infolist():
            if info.filename.upper() == name.upper():
                return zf.read(info)
        return None

    def _quicklook(self, record: SceneRecord, root: ET.Element, data: bytes) -> Quicklook | None:
        """DLR's own RGB quicklook. L1B is in sensor geometry, placed by the scene's corners;
        L1C/L2A are map-projected, placed by the corners of the orthorectified image."""
        import tifffile

        try:
            img = np.asarray(tifffile.imread(io.BytesIO(data)))
            if img.ndim == 3 and img.shape[0] in (3, 4) and img.shape[-1] not in (3, 4):
                img = np.moveaxis(img, 0, -1)  # planar (bands, rows, cols) -> (rows, cols, bands)
            if img.ndim != 3 or img.shape[-1] not in (3, 4) or img.dtype != np.uint8:
                log.info(
                    "no quicklook: unexpected QL_VNIR layout",
                    extra={"product_id": record.product_id, "shape": img.shape},
                )
                return None
            rgb = np.ascontiguousarray(img[..., :3])
            alpha = img[..., 3] > 0 if img.shape[-1] == 4 else None
        except (ValueError, OSError, RuntimeError, MemoryError) as exc:
            log.warning(
                "quicklook failed", extra={"product_id": record.product_id, "error": str(exc)}
            )
            return None
        ortho = _corners(root.find("specific/spatialCoverageOfOrthoScene/boundingPolygon"))
        scene = _corners(root.find("base/spatialCoverage/boundingPolygon"))
        source = scene if record.product_level == "L1B" else ortho
        corners = tuple(source[f] for f in FRAMES) if all(f in source for f in FRAMES) else None
        return Quicklook(rgb=rgb, alpha=alpha, corners=corners)  # type: ignore[arg-type]
