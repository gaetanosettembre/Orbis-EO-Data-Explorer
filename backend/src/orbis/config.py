"""Application settings: data directory and optional ``config.toml``.

Resolution order for the data directory: explicit argument, ``ORBIS_DATA_DIR`` environment
variable, then the per-user data directory (``%LOCALAPPDATA%\\Orbis`` on Windows,
``~/Library/Application Support/Orbis`` on macOS).

``config.toml`` (in the data directory, or given with ``--config``) may contain::

    [server]
    host = "127.0.0.1"   # "0.0.0.0" exposes the app on the LAN WITHOUT authentication
    port = 8000

    [watch]
    interval_minutes = 10   # how often folders marked "watch" are rescanned; 0 turns it off

    [updates]
    check = true   # the Info page asks GitHub (at most daily) whether a newer release exists

    [[sources]]
    name = "NAS"
    path = '\\\\NASCTO\\share\\PRISMA'
    watch = false
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from platformdirs import user_data_dir

from orbis.branding import APP_NAME, APP_SLUG

ENV_DATA_DIR = f"{APP_SLUG.upper()}_DATA_DIR"
ENV_CONFIG = f"{APP_SLUG.upper()}_CONFIG"


class ConfigError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class SourceConfig:
    name: str
    path: str
    watch: bool = False
    enabled: bool = True


@dataclass(frozen=True, slots=True)
class Settings:
    data_dir: Path
    host: str = "127.0.0.1"
    port: int = 8000
    sources: tuple[SourceConfig, ...] = field(default_factory=tuple)
    config_path: Path | None = None
    watch_interval_minutes: float = 10.0
    update_check: bool = True

    @property
    def db_path(self) -> Path:
        return self.data_dir / "index.sqlite3"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def quicklook_dir(self) -> Path:
        return self.data_dir / "quicklooks"

    @property
    def log_dir(self) -> Path:
        return self.data_dir / "logs"


def default_data_dir() -> Path:
    return Path(user_data_dir(APP_NAME, appauthor=False))


def load_settings(
    data_dir: Path | str | None = None, config_path: Path | str | None = None
) -> Settings:
    if data_dir is None:
        data_dir = os.environ.get(ENV_DATA_DIR) or default_data_dir()
    data_dir = Path(data_dir).expanduser()

    if config_path is None:
        env_cfg = os.environ.get(ENV_CONFIG)
        config_path = Path(env_cfg) if env_cfg else data_dir / "config.toml"
    config_path = Path(config_path).expanduser()

    if not config_path.is_file():
        return Settings(data_dir=data_dir, config_path=None)

    try:
        raw = tomllib.loads(config_path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, OSError) as exc:
        raise ConfigError(f"cannot read {config_path}: {exc}") from exc

    server = raw.get("server", {})
    watch = raw.get("watch", {})
    updates = raw.get("updates", {})
    if not isinstance(updates.get("check", True), bool):
        raise ConfigError(f"{config_path}: updates.check must be true or false")
    try:
        watch_interval = float(watch.get("interval_minutes", 10))
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{config_path}: watch.interval_minutes must be a number") from exc
    if watch_interval < 0:
        raise ConfigError(f"{config_path}: watch.interval_minutes cannot be negative")
    sources = []
    for i, item in enumerate(raw.get("sources", [])):
        try:
            sources.append(
                SourceConfig(
                    name=str(item["name"]).strip(),
                    path=str(item["path"]).strip(),
                    watch=bool(item.get("watch", False)),
                    enabled=bool(item.get("enabled", True)),
                )
            )
        except KeyError as exc:
            raise ConfigError(f"{config_path}: sources[{i}] is missing {exc}") from exc

    return Settings(
        data_dir=data_dir,
        host=str(server.get("host", "127.0.0.1")),
        port=int(server.get("port", 8000)),
        sources=tuple(sources),
        config_path=config_path,
        watch_interval_minutes=watch_interval,
        update_check=updates.get("check", True),
    )
