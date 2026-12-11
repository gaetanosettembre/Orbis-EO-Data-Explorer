"""Registry of mission readers. A reader module registers itself with ``@register``."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import TypeVar

from orbis.readers.base import MissionReader

_READERS: dict[str, MissionReader] = {}

R = TypeVar("R", bound=type)


def register(cls: R) -> R:
    """Class decorator: instantiate the reader and add it to the registry."""
    instance = cls()
    if not isinstance(instance, MissionReader):
        raise TypeError(f"{cls.__name__} does not implement MissionReader")
    if instance.name in _READERS:
        raise ValueError(f"a reader named {instance.name!r} is already registered")
    _READERS[instance.name] = instance
    return cls


def all_readers() -> list[MissionReader]:
    return list(_READERS.values())


def get_reader(name: str) -> MissionReader:
    return _READERS[name]


def reader_for_zip(member_names: Sequence[str]) -> MissionReader | None:
    """First registered reader that recognises a zip by its member names, or None."""
    for reader in _READERS.values():
        if reader.claims_zip(member_names):
            return reader
    return None


def reader_for(path: Path) -> MissionReader | None:
    """First registered reader that claims the file, or None."""
    for reader in _READERS.values():
        if reader.can_handle(path):
            return reader
    return None
