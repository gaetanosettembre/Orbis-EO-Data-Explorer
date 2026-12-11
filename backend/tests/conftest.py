from __future__ import annotations

import os
from pathlib import Path

import pytest

from orbis.db import connect


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "appdata" / "index.sqlite3")
    yield c
    c.close()


@pytest.fixture
def cache_dir(tmp_path) -> Path:
    return tmp_path / "appdata" / "cache"


def snapshot_tree(root: Path) -> dict[str, tuple[int, int]]:
    """Relative path -> (size, mtime_ns) for every file and folder under root."""
    out: dict[str, tuple[int, int]] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames + filenames:
            p = Path(dirpath) / name
            st = p.stat()
            out[p.relative_to(root).as_posix()] = (st.st_size if p.is_file() else 0, st.st_mtime_ns)
    return out
