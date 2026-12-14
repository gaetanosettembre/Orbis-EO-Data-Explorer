"""SQLite access and versioned migrations (plain numbered SQL files)."""

from __future__ import annotations

import logging
import re
import sqlite3
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path

log = logging.getLogger(__name__)

_MIGRATION_RE = re.compile(r"^(\d{4})_.+\.sql$")

#: How long a write waits for another connection's write to finish before SQLite gives up
#: with "database is locked" (the API then answers 503).
BUSY_TIMEOUT_SECONDS = 30.0


def utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def connect(db_path: Path, *, run_migrations: bool = True) -> sqlite3.Connection:
    """Open the index database and (by default) bring the schema up to date."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=BUSY_TIMEOUT_SECONDS, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    if run_migrations:
        migrate(conn)
    return conn


def _migrations() -> list[tuple[int, str, str]]:
    found = []
    for entry in resources.files("orbis.migrations").iterdir():
        match = _MIGRATION_RE.match(entry.name)
        if match:
            found.append((int(match[1]), entry.name, entry.read_text(encoding="utf-8")))
    return sorted(found)


def schema_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def migrate(conn: sqlite3.Connection) -> None:
    current = schema_version(conn)
    for version, name, sql in _migrations():
        if version <= current:
            continue
        log.info("applying migration", extra={"migration": name})
        with conn:
            conn.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {version};\nCOMMIT;")
