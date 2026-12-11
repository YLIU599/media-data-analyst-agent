"""FastAPI application: REST API under /api/v2 and the built React frontend at /."""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.errors import install_error_handlers
from app.api.routes_analyses import router as analyses_router
from app.api.routes_health import router as health_router
from app.api.routes_sources import router as sources_router
from app.core.config import Settings, get_settings
from app.core.ratelimit import RateLimits
from app.sources.registry import SourceRegistry, build_registry
from app.storage.memory import InMemoryRunStore

FRONTEND_DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
VERSION = "2.0.0"


def create_app(
    settings: Settings | None = None,
    registry: SourceRegistry | None = None,
    store=None,
) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    app = FastAPI(
        title="Media Data Analyst Agent",
        version=VERSION,
        description="Multi-agent data analyst for media rating data (Bangumi API and an IMDb lakehouse).",
    )
    app.state.settings = settings
    app.state.registry = registry or build_registry(settings)
    app.state.store = store or InMemoryRunStore()
    app.state.limits = RateLimits(settings)

    install_error_handlers(app)
    app.include_router(health_router)
    app.include_router(sources_router)
    app.include_router(analyses_router)

    if FRONTEND_DIST.is_dir():
        assets = FRONTEND_DIST / "assets"
        if assets.is_dir():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str):
            if path.startswith("api/"):
                return JSONResponse(status_code=404, content={"error": {"code": "not_found", "message": "Unknown API path."}})
            candidate = (FRONTEND_DIST / path).resolve()
            if path and candidate.is_file() and FRONTEND_DIST in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(FRONTEND_DIST / "index.html")

    return app


app = create_app()
