"""Mission-agnostic data model, loosely based on a STAC Item."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

import numpy as np


class GeometrySource(StrEnum):
    """How a scene's geometry was obtained, from best to worst."""

    FOOTPRINT = "footprint"  # outer boundary of the geolocation grid
    BBOX = "bbox"  # corner coordinates from metadata
    NONE = "none"  # no geometry available

    @property
    def rank(self) -> int:
        return {"footprint": 2, "bbox": 1, "none": 0}[self.value]


class ContainerType(StrEnum):
    HE5 = "he5"
    ZIP = "zip"
    FOLDER = "folder"  # an unpacked product; its location points at the product's main file


class IndexStatus(StrEnum):
    """Outcome of reading one file."""

    OK = "ok"  # light read succeeded
    ERROR = "error"  # metadata read failed; scene built from filename only


Bbox = tuple[float, float, float, float]  # west, south, east, north (west > east across 180°)


@dataclass(slots=True)
class FilenameInfo:
    """What a reader can tell from the filename alone."""

    product_id: str
    mission: str
    product_level: str | None = None
    processing: str | None = None
    datetime_start: datetime | None = None
    datetime_end: datetime | None = None
    extra: dict[str, Any] = field(default_factory=dict)


Corner = tuple[float, float]  # (lon, lat)


@dataclass(slots=True)
class Quicklook:
    """An RGB preview a reader produced during its light read."""

    rgb: np.ndarray  # (rows, cols, 3) uint8; row 0 is the first image line
    alpha: np.ndarray | None = None  # (rows, cols) bool, True where the image has data
    #: Map position of the image's top-left, top-right, bottom-right, bottom-left corners.
    corners: tuple[Corner, Corner, Corner, Corner] | None = None


@dataclass(slots=True)
class SceneRecord:
    """One scene (product) as produced by a reader's light read."""

    product_id: str
    mission: str
    platform: str | None = None
    instrument: str | None = None
    product_level: str | None = None
    processing: str | None = None
    datetime_start: datetime | None = None
    datetime_end: datetime | None = None
    geometry: dict[str, Any] | None = None  # GeoJSON geometry, EPSG:4326
    bbox: Bbox | None = None
    geometry_source: GeometrySource = GeometrySource.NONE
    cloud_cover: float | None = None
    properties: dict[str, Any] = field(default_factory=dict)
    quicklook: Quicklook | None = None  # only when ReadContext.quicklook was set

    @classmethod
    def from_filename(cls, info: FilenameInfo, **kwargs: Any) -> SceneRecord:
        return cls(
            product_id=info.product_id,
            mission=info.mission,
            product_level=info.product_level,
            processing=info.processing,
            datetime_start=info.datetime_start,
            datetime_end=info.datetime_end,
            properties=dict(info.extra),
            **kwargs,
        )


@dataclass(slots=True)
class FileLocation:
    """Where one copy of a scene is stored."""

    source_id: int
    path: str  # absolute path, native separators
    rel_path: str  # relative to the source root, always with forward slashes
    container: ContainerType
    size: int
    mtime: float
