"""FastAPI application factory. Owner: Wassim (OPS-01 / SYS-05).

Development: `uv run uvicorn app.main:app --reload --port 8000` (from backend/).
Production: the same app also serves the built SPA (web/dist) on the same origin.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api import routes_health, routes_runs, routes_sessions, routes_world
from app.api.errors import TraceError, install_error_handlers
from app.config import APP_VERSION, get_settings

API_PREFIX = "/api"


def create_app() -> FastAPI:
    app = FastAPI(
        title="TRACE API",
        version=APP_VERSION,
        description=(
            "TRACE — agentic disruption intelligence for logistics. "
            "Phase: integration. Sessions, world, graph, runs, events (JSON polling and "
            "fetch-SSE) and scenarios run on the deterministic engine; endpoints marked "
            "PLANNED return 501 NOT_IMPLEMENTED. All data is synthetic."
        ),
        separate_input_output_schemas=False,
    )
    install_error_handlers(app)

    api = APIRouter(prefix=API_PREFIX)
    api.include_router(routes_health.router)
    api.include_router(routes_sessions.router)
    api.include_router(routes_world.router)
    api.include_router(routes_runs.router)

    @api.api_route(
        "/{path:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        include_in_schema=False,
    )
    def api_not_found(path: str) -> None:
        raise TraceError(404, "NOT_FOUND", f"Unknown API route: /api/{path}")

    app.include_router(api)
    _mount_spa(app, get_settings().static_dir)
    return app


def _mount_spa(app: FastAPI, static_dir: Path | None) -> None:
    """Serve the built frontend with an index.html fallback for client-side routes."""
    if static_dir is None:
        return
    assets = static_dir / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")
    index = static_dir / "index.html"
    root = static_dir.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        candidate = (static_dir / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(root):
            return FileResponse(candidate)
        return FileResponse(index)


app = create_app()
