"""FastAPI application factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from orbis import __version__
from orbis.api.routes import router
from orbis.branding import APP_NAME, APP_TAGLINE
from orbis.config import Settings, load_settings
from orbis.db import connect
from orbis.scan_manager import ScanManager
from orbis.store import sync_config_sources
from orbis.watcher import Watcher

log = logging.getLogger(__name__)

#: Where `npm run build` puts the frontend (see frontend/vite.config.ts).
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

_NO_UI = f"""<!doctype html><meta charset="utf-8"><title>{APP_NAME}</title>
<body style="font-family:system-ui;max-width:40em;margin:3em auto;line-height:1.5">
<h1>{APP_NAME} API is running</h1>
<p>The web interface has not been built yet. Run <code>npm install</code> and
<code>npm run build</code> in the <code>frontend</code> folder, then restart.</p>
<p>The API documentation is at <a href="/api/docs">/api/docs</a>.</p></body>"""


def create_app(settings: Settings | None = None, static_dir: Path | None = STATIC_DIR) -> FastAPI:
    settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        conn = connect(settings.db_path)  # applies migrations once at startup
        try:
            sync_config_sources(conn, settings)
        finally:
            conn.close()
        app.state.scans = ScanManager(settings.db_path, settings.cache_dir, settings.quicklook_dir)
        app.state.watcher = Watcher(app.state.scans, settings.watch_interval_minutes)
        app.state.watcher.start()
        log.info("started", extra={"data_dir": str(settings.data_dir), "host": settings.host})
        try:
            yield
        finally:
            app.state.watcher.stop()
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
    # Compresses the UI bundle and the offline basemap; also large scene lists over the LAN.
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.include_router(router)
    if static_dir is not None and (static_dir / "index.html").is_file():
        # Registered after the API router, so /api/* never falls through to the UI.
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="ui")
    else:

        @app.get("/", include_in_schema=False)
        def no_ui() -> HTMLResponse:
            return HTMLResponse(_NO_UI)

    return app
