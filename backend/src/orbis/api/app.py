"""FastAPI application factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from orbis import __version__
from orbis.api.routes import router
from orbis.branding import APP_NAME, APP_TAGLINE
from orbis.config import Settings, load_settings
from orbis.db import connect
from orbis.scan_manager import ScanManager
from orbis.store import sync_config_sources

log = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        conn = connect(settings.db_path)  # applies migrations once at startup
        try:
            sync_config_sources(conn, settings)
        finally:
            conn.close()
        app.state.scans = ScanManager(settings.db_path, settings.cache_dir)
        log.info("started", extra={"data_dir": str(settings.data_dir), "host": settings.host})
        try:
            yield
        finally:
            app.state.scans.shutdown()

    app = FastAPI(
        title=f"{APP_NAME} API",
        description=f"{APP_NAME} · {APP_TAGLINE}: index of satellite products and their locations.",
        version=__version__,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.include_router(router)
    return app
