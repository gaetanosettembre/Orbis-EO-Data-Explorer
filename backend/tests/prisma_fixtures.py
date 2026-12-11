"""Synthetic PRISMA-like HDF5 files mirroring the verified real layout (tiny arrays).

See docs/prisma-structure.md for the structure these mirror.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import h5py
import numpy as np

# Swath / geolocation dataset names per level, as found in real products.
LAYOUT = {
    "L1": ("PRS_L1_HCO", "Latitude_VNIR", "Longitude_VNIR", "float32", True),
    "L2B": ("PRS_L2B_HCO", "Latitude", "Longitude", "float64", False),
    "L2C": ("PRS_L2C_HCO", "Latitude", "Longitude", "float64", False),
    "L2D": ("PRS_L2D_HCO", "Latitude", "Longitude", "float64", False),
}


def prisma_name(
    level: str = "L1", start: str = "20210107160309", stop: str = "20210107160313"
) -> str:
    processing = "STD_OFFL" if level == "L1" else "STD"
    return f"PRS_{level}_{processing}_{start}_{stop}_0001"


def swath_grid(
    center_lon: float, center_lat: float, size: int = 20, half_extent: float = 0.15, angle_deg=12.0
) -> tuple[np.ndarray, np.ndarray]:
    """A rotated square lat/lon grid around a centre, like a PRISMA swath."""
    t = np.linspace(-half_extent, half_extent, size)
    cols, rows = np.meshgrid(t, -t)  # row 0 is the "top" of the image
    a = np.deg2rad(angle_deg)
    lon = center_lon + cols * np.cos(a) - rows * np.sin(a)
    lat = center_lat + cols * np.sin(a) + rows * np.cos(a)
    return lat, lon


def write_prisma_he5(
    path: Path,
    level: str = "L1",
    *,
    center: tuple[float, float] = (-79.81, 21.83),  # (lon, lat)
    grid: tuple[np.ndarray, np.ndarray] | None = None,
    with_geolocation: bool = True,
    with_corners: bool | None = None,
    cloudy_pct: float | None = 1.81,
    l1_cc_pct: float | None = 1.86,
    processing_level_attr: str | None = None,
    start_iso: str = "2021-01-07T16:03:09.159999",
    stop_iso: str = "2021-01-07T16:03:13.465690",
) -> Path:
    swath, lat_name, lon_name, dtype, chunked = LAYOUT[level]
    lat, lon = grid if grid is not None else swath_grid(*center)
    if with_corners is None:
        with_corners = level in ("L2C", "L2D")

    path.parent.mkdir(parents=True, exist_ok=True)
    with h5py.File(path, "w") as f:
        a = f.attrs
        a["Product_Name"] = path.with_suffix(".he5").name
        a["Product_ID"] = f"PRS_{level}_STD"
        a["Processing_Level"] = processing_level_attr or level[1:]
        a["Product_StartTime"] = start_iso
        a["Product_StopTime"] = stop_iso
        a["Processor_Name"] = "L1_A_EO" if level == "L1" else level
        a["Processor_Version"] = "4.5-0"
        a["Acquisition_Station"] = "CNM"
        a["Image_ID"] = np.int32(16926)
        a["Sun_azimuth_angle"] = np.float32(154.18)
        a["Sun_zenith_angle"] = np.float32(48.45)
        a["List_Cw_Vnir"] = np.linspace(400, 1000, 66, dtype="float32")  # array attr: ignored
        if l1_cc_pct is not None:
            a["L1_Quality_CCPerc"] = np.float32(l1_cc_pct)
        if cloudy_pct is not None and level != "L1":
            a["Cloudy_pixels_percentage"] = np.float32(cloudy_pct)
        if level == "L2D":
            a["Epsg_Code"] = np.int32(32617)
        if with_corners:
            corners = {
                "UL": (lat[0, 0], lon[0, 0]),
                "UR": (lat[0, -1], lon[0, -1]),
                "LR": (lat[-1, -1], lon[-1, -1]),
                "LL": (lat[-1, 0], lon[-1, 0]),
            }
            for key, (la, lo) in corners.items():
                a[f"Product_{key}corner_lat"] = np.float32(la)
                a[f"Product_{key}corner_long"] = np.float32(lo)

        f.create_group("HDFEOS INFORMATION").attrs["HDFEOSVersion"] = "HDFEOS_5.1.15"
        sw = f.create_group(f"HDFEOS/SWATHS/{swath}")
        data = sw.create_group("Data Fields")
        data.create_dataset("VNIR_Cube", data=np.zeros((lat.shape[0], 3, lat.shape[1]), "uint16"))
        if with_geolocation:
            geo = sw.create_group("Geolocation Fields")
            kw = {"chunks": lat.shape, "compression": "gzip"} if chunked else {}
            geo.create_dataset(lat_name, data=lat.astype(dtype), **kw)
            geo.create_dataset(lon_name, data=lon.astype(dtype), **kw)
            geo.create_dataset("Time", data=np.zeros(lat.shape[0]))
        # A panchromatic swath with a different grid, which the reader must not prefer.
        pco = f.create_group(f"HDFEOS/SWATHS/PRS_{level}_PCO/Geolocation Fields")
        pco.create_dataset("Latitude", data=np.full((4, 4), 10.0))
        pco.create_dataset("Longitude", data=np.full((4, 4), 10.0))
    return path


def zip_file(
    src: Path, dest: Path, *, compression: int = zipfile.ZIP_DEFLATED, arcname=None
) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", compression=compression) as zf:
        zf.write(src, arcname=arcname or src.name)
    return dest


def write_corrupt(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89HDF\r\n\x1a\n" + b"this is not really hdf5" * 10)
    return path
