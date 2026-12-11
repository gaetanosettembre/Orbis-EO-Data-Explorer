"""The interface every mission reader implements."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Protocol, runtime_checkable

from orbis.models import FilenameInfo, SceneRecord


@dataclass(frozen=True, slots=True)
class ReadContext:
    """Resources a reader may use. ``cache_dir`` is the only place it may write to."""

    cache_dir: Path | None = None


class ReaderError(Exception):
    """A file could not be read; the scanner logs it and falls back to filename info."""


@runtime_checkable
class MissionReader(Protocol):
    """A plugin that understands the original products of one mission.

    Readers must be strictly read-only on the files they are given.
    """

    #: Short unique identifier, e.g. "prisma".
    name: ClassVar[str]
    #: Display name of the mission, e.g. "PRISMA".
    mission: ClassVar[str]

    def can_handle(self, path: Path) -> bool:
        """Fast check based on the filename/extension only (no I/O)."""
        ...

    def parse_filename(self, path: Path) -> FilenameInfo:
        """Information encoded in the filename. Raises ``ValueError`` if not recognised."""
        ...

    def read_metadata(self, path: Path, ctx: ReadContext) -> SceneRecord:
        """Light read: headers, attributes and geolocation only. Raises ``ReaderError``."""
        ...
