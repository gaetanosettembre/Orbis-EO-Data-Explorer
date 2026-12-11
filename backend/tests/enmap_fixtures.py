"""Synthetic EnMAP products mirroring the verified real layout (tiny files).

See docs/enmap-structure.md for the structure these mirror.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import numpy as np
import tifffile


def enmap_name(level: str = "L2A", start: str = "20220612T105735", processed="20260529T090933"):
    return f"ENMAP01-____{level}-DT0000001049_{start}Z_028_V010506_{processed}Z"


CORNERS = {  # (lat, lon) as in the real Tyrol product's L1C/L2A metadata
    "upper_left": (47.2604333, 10.6614318),
    "lower_left": (46.9881265, 10.5540452),
    "lower_right": (46.9276361, 10.9459049),
    "upper_right": (47.1991181, 11.0588847),
}
ORTHO = {
    "upper_left": (47.2618804, 10.5621411),
    "lower_left": (46.9337325, 10.5525709),
    "lower_right": (46.9259311, 11.048483),
    "upper_right": (47.2539894, 11.0611054),
}


def _polygon(corners: dict[str, tuple[float, float]]) -> str:
    order = ["upper_left", "lower_left", "lower_right", "upper_right", "upper_left"]
    pts = "".join(
        f"<point><frame>{f}</frame><latitude unit='DEG'>{corners[f][0]}</latitude>"
        f"<longitude unit='DEG'>{corners[f][1]}</longitude><utcTime>NA</utcTime></point>"
        for f in order
    )
    return f"<boundingPolygon>{pts}<point><frame>center</frame><latitude>47.1</latitude><longitude>10.8</longitude></point></boundingPolygon>"


def metadata_xml(level: str = "L2A", cloud: int | str = 3) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<level_X>
  <metadata><name>{enmap_name(level)}-METADATA.XML</name></metadata>
  <processing><correctionType>Land_Mode</correctionType><mapProjection>UTM_Zone_of_Scene_Center</mapProjection></processing>
  <base>
    <spatialCoverage>{_polygon(CORNERS)}</spatialCoverage>
    <temporalCoverage><startTime>2022-06-12T10:57:35.160668Z</startTime><stopTime>2022-06-12T10:57:39.695369Z</stopTime></temporalCoverage>
    <revision>01.05.06</revision>
    <level>{level}</level>
  </base>
  <specific>
    <qualityFlag><cloudCover>{cloud}</cloudCover><hazeCover>5</hazeCover><cirrusCover>13</cirrusCover><snowCover>5</snowCover></qualityFlag>
    <orbitNo>1058</orbitNo>
    <orbitDirection>DESCENDING</orbitDirection>
    <productType>STANDARD_ALL</productType>
    <sunElevationAngle><upper_left unit="DEG">65.5</upper_left><center unit="DEG">65.76701</center></sunElevationAngle>
    <sunAzimuthAngle><center unit="DEG">169.297249</center></sunAzimuthAngle>
    <spatialCoverageOfOrthoScene>{_polygon(ORTHO)}</spatialCoverageOfOrthoScene>
  </specific>
</level_X>
"""


def quicklook_tif(path: Path, rows: int = 24, cols: int = 30) -> Path:
    """4-band uint8 RGBA stored planar (separate), like DLR's QL_VNIR.TIF."""
    img = np.zeros((4, rows, cols), dtype="uint8")
    img[0] = np.linspace(0, 255, cols, dtype="uint8")[None, :]
    img[1] = 120
    img[2] = np.linspace(255, 0, rows, dtype="uint8")[:, None]
    img[3, 2:-2, 2:-2] = 255  # transparent border
    tifffile.imwrite(
        path, img, photometric="rgb", planarconfig="separate", extrasamples=["unassalpha"]
    )
    return path


def write_enmap_product(
    folder: Path, level: str = "L2A", *, with_quicklook: bool = True, cloud: int | str = 3
) -> Path:
    """An unpacked product folder; returns the path of its metadata file."""
    name = enmap_name(level)
    product = folder / name
    product.mkdir(parents=True, exist_ok=True)
    meta = product / f"{name}-METADATA.XML"
    meta.write_text(metadata_xml(level, cloud), encoding="utf-8")
    (product / f"{name}-SPECTRAL_IMAGE.BSQ").write_bytes(b"\0" * 64)  # never read
    (product / f"{name}-HISTORY.XML").write_text("<history/>", encoding="utf-8")
    if with_quicklook:
        quicklook_tif(product / f"{name}-QL_VNIR.TIF")
    return meta


def zip_product(meta: Path, dest: Path) -> Path:
    """Zip a product folder (members keep the folder name), like DLR's deliveries."""
    product = meta.parent
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(product.iterdir()):
            zf.write(f, arcname=f"{product.name}/{f.name}")
    return dest
