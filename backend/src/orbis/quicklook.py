"""Mission-agnostic quicklooks: contrast stretch, downsampling and PNG files.

Readers produce a :class:`~orbis.models.Quicklook` (an RGB array plus the map position of
its corners) during their light read; this module turns it into a small PNG in the app's
own data directory. Nothing is ever written next to the source files.
"""

from __future__ import annotations

import os
import re
import struct
import tempfile
import zlib
from pathlib import Path

import numpy as np

from orbis.models import Quicklook

MAX_SIZE = 768  # longest side of a stored quicklook, in pixels
STRETCH_PERCENTILES = (2.0, 98.0)


def stretch(band: np.ndarray, valid: np.ndarray | None = None) -> np.ndarray:
    """Linear 2-98 % percentile stretch of one band to uint8, computed on valid pixels."""
    data = np.asarray(band, dtype="float64")
    mask = np.isfinite(data) if valid is None else (valid & np.isfinite(data))
    if not mask.any():
        return np.zeros(data.shape, dtype="uint8")
    lo, hi = np.percentile(data[mask], STRETCH_PERCENTILES)
    if hi <= lo:
        hi = lo + 1.0
    out = np.clip((data - lo) / (hi - lo), 0.0, 1.0) * 255.0
    out[~mask] = 0
    return out.round().astype("uint8")


def rgb_from_bands(
    red: np.ndarray, green: np.ndarray, blue: np.ndarray, valid: np.ndarray | None = None
) -> np.ndarray:
    """Stack three bands into an (rows, cols, 3) uint8 image, each band stretched alone."""
    return np.dstack([stretch(b, valid) for b in (red, green, blue)])


def _block_mean(a: np.ndarray, factor: int) -> np.ndarray:
    rows, cols = (a.shape[0] // factor) * factor, (a.shape[1] // factor) * factor
    a = a[:rows, :cols].astype("float32")
    shape = (rows // factor, factor, cols // factor, factor, *a.shape[2:])
    return a.reshape(shape).mean(axis=(1, 3))


def downsample(ql: Quicklook, max_size: int = MAX_SIZE) -> Quicklook:
    """Shrink by an integer factor (block average) so the longest side is <= max_size."""
    rows, cols = ql.rgb.shape[:2]
    factor = int(np.ceil(max(rows, cols) / max_size))
    if factor <= 1:
        return ql
    rgb = _block_mean(ql.rgb, factor).round().astype("uint8")
    alpha = None
    if ql.alpha is not None:
        alpha = _block_mean(ql.alpha.astype("float32"), factor) >= 0.5
    return Quicklook(rgb=rgb, alpha=alpha, corners=ql.corners)


def encode_png(rgb: np.ndarray, alpha: np.ndarray | None = None) -> bytes:
    """Encode an (rows, cols, 3) uint8 image as an 8-bit RGB or RGBA PNG (stdlib only)."""
    if rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.dtype != np.uint8:
        raise ValueError("expected an (rows, cols, 3) uint8 array")
    rows, cols = rgb.shape[:2]
    if alpha is not None:
        pixels = np.dstack([rgb, np.where(alpha, 255, 0).astype("uint8")])
        color_type = 6  # RGBA
    else:
        pixels = rgb
        color_type = 2  # RGB
    raw = np.hstack([np.zeros((rows, 1), dtype="uint8"), pixels.reshape(rows, -1)])  # filter 0

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", cols, rows, 8, color_type, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw.tobytes(), 6))
        + chunk(b"IEND", b"")
    )


def file_name(product_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", product_id) + ".png"


def save(ql: Quicklook, directory: Path, product_id: str) -> str:
    """Write the quicklook PNG atomically; returns its file name inside ``directory``."""
    small = downsample(ql)
    data = encode_png(small.rgb, small.alpha)
    directory.mkdir(parents=True, exist_ok=True)
    name = file_name(product_id)
    fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        Path(tmp).replace(directory / name)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return name
