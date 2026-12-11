"""Read-only access to HDF5 files, loose or inside a ZIP archive.

Files are always opened through a Python file object in binary read mode, which keeps
access read-only at the OS level and avoids HDF5's own handling of non-ASCII and UNC
paths on Windows.

ZIP members: an uncompressed (stored) member is read in place through ``zipfile``. A
compressed (deflated) member is extracted to the app's cache directory (never next to
the source) and deleted right after reading. Streaming a deflated member is far slower
(measured on real ASI zips: ~36 s vs ~4 s for extraction plus read) because HDF5 seeks
backwards and every backward seek restarts decompression. If the cache lacks free space,
the member is streamed anyway.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
import zipfile
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path

import h5py

log = logging.getLogger(__name__)

HDF5_SUFFIXES = (".he5", ".h5", ".hdf5")


class ContainerError(Exception):
    """The container could not be opened or holds no usable HDF5 member."""


def pick_zip_member(zf: zipfile.ZipFile, expected_stem: str | None = None) -> zipfile.ZipInfo:
    members = [
        i for i in zf.infolist() if not i.is_dir() and i.filename.lower().endswith(HDF5_SUFFIXES)
    ]
    if not members:
        raise ContainerError("no HDF5 member found in zip")
    if expected_stem:
        for info in members:
            if Path(info.filename).stem.lower() == expected_stem.lower():
                return info
    if len(members) > 1:
        log.warning(
            "zip holds several HDF5 members, using the first",
            extra={"zip_path": zf.filename, "member": members[0].filename, "count": len(members)},
        )
    return members[0]


@contextmanager
def open_hdf5(path: Path, cache_dir: Path | None = None) -> Iterator[h5py.File]:
    """Open a loose HDF5 file or the HDF5 member of a ZIP archive, read-only."""
    path = Path(path)
    if path.suffix.lower() == ".zip":
        with _open_from_zip(path, cache_dir) as h5:
            yield h5
        return
    with path.open("rb") as fh, h5py.File(fh, "r") as h5:
        yield h5


@contextmanager
def _open_from_zip(path: Path, cache_dir: Path | None) -> Iterator[h5py.File]:
    try:
        zf = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise ContainerError(f"unreadable zip: {exc}") from exc
    with zf:
        info = pick_zip_member(zf, expected_stem=path.stem)
        if info.compress_type == zipfile.ZIP_STORED or not _can_extract(info, cache_dir):
            with _stream_member(zf, info) as h5:
                yield h5
            return
        assert cache_dir is not None  # guaranteed by _can_extract
        with ExitStack() as stack:
            try:
                tmp_path = stack.enter_context(_extract_to_cache(zf, info, cache_dir))
            except (OSError, zipfile.BadZipFile, EOFError) as exc:
                raise ContainerError(f"cannot extract zip member {info.filename}: {exc}") from exc
            fh = stack.enter_context(tmp_path.open("rb"))
            yield stack.enter_context(h5py.File(fh, "r"))


@contextmanager
def _stream_member(zf: zipfile.ZipFile, info: zipfile.ZipInfo) -> Iterator[h5py.File]:
    try:
        member = zf.open(info)
    except (zipfile.BadZipFile, OSError, NotImplementedError) as exc:
        raise ContainerError(f"cannot open zip member {info.filename}: {exc}") from exc
    try:
        try:
            h5 = h5py.File(member, "r")
        except Exception as exc:
            raise ContainerError(f"zip member {info.filename} is not readable HDF5: {exc}") from exc
        with h5:
            yield h5
    finally:
        member.close()


def _can_extract(info: zipfile.ZipInfo, cache_dir: Path | None) -> bool:
    """Whether a compressed member can be extracted to the cache (enough free space)."""
    if cache_dir is None:
        return False
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(cache_dir).free
    except OSError:
        return False
    if free < info.file_size * 1.1 + 512 * 1024 * 1024:
        log.warning(
            "not enough free space in cache to extract, streaming instead (slow)",
            extra={"member": info.filename, "size": info.file_size, "free": free},
        )
        return False
    return True


@contextmanager
def _extract_to_cache(
    zf: zipfile.ZipFile, info: zipfile.ZipInfo, cache_dir: Path
) -> Iterator[Path]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix="zipmember-", dir=cache_dir))
    try:
        target = tmp_dir / Path(info.filename).name
        with zf.open(info) as src, target.open("wb") as dst:
            shutil.copyfileobj(src, dst, length=4 * 1024 * 1024)
        yield target
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def scalar_attr(obj: h5py.HLObject, name: str) -> object | None:
    """Return a scalar attribute as a plain Python value (str/int/float), or None."""
    if name not in obj.attrs:
        return None
    value = obj.attrs[name]
    if hasattr(value, "shape") and getattr(value, "size", 1) != 1:
        return None
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    if isinstance(value, str):
        value = value.strip()
    return value
