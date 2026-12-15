"""Facts for the Info page: version, licence, changelog, contributors and where data lives."""

from __future__ import annotations

import platform
import sqlite3
import sys
from pathlib import Path
from typing import Any

from orbis import __version__
from orbis.branding import APP_AUTHOR, APP_LICENSE, APP_NAME, APP_REPOSITORY, APP_TAGLINE
from orbis.config import Settings
from orbis.db import schema_version

PACKAGE_DIR = Path(__file__).resolve().parent
# A wheel carries these files in orbis/_about (see pyproject.toml); a checkout or a release
# folder has them at the repository root.
SEARCH_DIRS = (PACKAGE_DIR / "_about", PACKAGE_DIR.parents[2])
DOCUMENTS = {"changelog": "CHANGELOG.md", "contributors": "CONTRIBUTORS.md", "notice": "NOTICE"}
MAX_DOC_BYTES = 512 * 1024


def read_document(name: str) -> str | None:
    """Text of one of DOCUMENTS' files, or None when this copy of Orbis does not ship it."""
    for folder in SEARCH_DIRS:
        path = folder / name
        try:
            if path.is_file() and path.stat().st_size <= MAX_DOC_BYTES:
                return path.read_text(encoding="utf-8")
        except OSError:
            continue
    return None


def _size(path: Path) -> int:
    try:
        if path.is_file():
            return path.stat().st_size
        if path.is_dir():
            return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    except OSError:
        pass
    return 0


def info(conn: sqlite3.Connection, settings: Settings) -> dict[str, Any]:
    def count(sql: str) -> int:
        return conn.execute(sql).fetchone()[0]

    db = settings.db_path
    return {
        "app": APP_NAME,
        "tagline": APP_TAGLINE,
        "version": __version__,
        "author": APP_AUTHOR,
        "license": APP_LICENSE,
        "repository": APP_REPOSITORY,
        "update_check": settings.update_check,
        **{key: read_document(name) for key, name in DOCUMENTS.items()},
        "system": {
            "data_dir": str(settings.data_dir),
            "index_file": str(db),
            "index_bytes": sum(_size(db.with_name(db.name + s)) for s in ("", "-wal", "-shm")),
            "quicklook_bytes": _size(settings.quicklook_dir),
            "log_file": str(settings.log_dir / "orbis.log"),
            "config_file": str(settings.config_path) if settings.config_path else None,
            "schema_version": schema_version(conn),
            "sources": count("SELECT COUNT(*) FROM sources"),
            "scenes": count("SELECT COUNT(*) FROM scenes"),
            "files": count("SELECT COUNT(*) FROM locations"),
            "python": sys.version.split()[0],
            "platform": f"{platform.system()} {platform.release()}",
        },
    }
