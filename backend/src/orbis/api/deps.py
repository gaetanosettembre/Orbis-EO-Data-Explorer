"""Shared FastAPI dependencies."""

from __future__ import annotations

import ipaddress
import sqlite3
from collections.abc import Iterator
from datetime import date
from typing import Annotated, Literal

from fastapi import Depends, HTTPException, Query, Request

from orbis.config import Settings
from orbis.db import connect
from orbis.queries import SceneFilters
from orbis.scan_manager import ScanManager


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_conn(request: Request) -> Iterator[sqlite3.Connection]:
    conn = connect(request.app.state.settings.db_path, run_migrations=False)
    try:
        yield conn
    finally:
        conn.close()


def get_scans(request: Request) -> ScanManager:
    return request.app.state.scans


def is_loopback(host: str | None) -> bool:
    if not host:
        return False
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def client_is_local(request: Request) -> bool:
    """True when the browser runs on the same machine as the server."""
    override = getattr(request.app.state, "client_is_local_override", None)
    if override is not None:
        return bool(override)
    return is_loopback(request.client.host if request.client else None)


def scene_filters(
    mission: Annotated[list[str] | None, Query(description="Mission(s), e.g. PRISMA")] = None,
    level: Annotated[list[str] | None, Query(description="Product level(s), e.g. L1, L2C")] = None,
    date_from: Annotated[
        date | None, Query(description="Acquisition start ≥ this day (UTC)")
    ] = None,
    date_to: Annotated[date | None, Query(description="Acquisition start ≤ this day (UTC)")] = None,
    cloud_min: Annotated[float | None, Query(ge=0, le=100)] = None,
    cloud_max: Annotated[float | None, Query(ge=0, le=100)] = None,
    include_unknown_cloud: Annotated[
        bool, Query(description="Also return scenes whose cloud cover is unknown")
    ] = True,
    source: Annotated[list[int] | None, Query(description="Source id(s)")] = None,
    reachability: Literal["any", "reachable", "unreachable"] = "any",
    q: Annotated[str | None, Query(description="Text in product ID or file path")] = None,
) -> SceneFilters:
    if cloud_min is not None and cloud_max is not None and cloud_min > cloud_max:
        raise HTTPException(422, "cloud_min must not exceed cloud_max")
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(422, "date_from must not be after date_to")
    return SceneFilters(
        missions=mission or [],
        levels=level or [],
        date_from=date_from,
        date_to=date_to,
        cloud_min=cloud_min,
        cloud_max=cloud_max,
        include_unknown_cloud=include_unknown_cloud,
        source_ids=source or [],
        reachability=reachability,
        q=q,
    )


Conn = Annotated[sqlite3.Connection, Depends(get_conn)]
Filters = Annotated[SceneFilters, Depends(scene_filters)]
Scans = Annotated[ScanManager, Depends(get_scans)]
