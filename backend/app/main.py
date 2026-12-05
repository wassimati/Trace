"""FastAPI application factory. Owner: Wassim (OPS-01 / SYS-05).

Development: `uv run uvicorn app.main:app --reload --port 8000` (from backend/).
Production: the same app also serves the built SPA (web/dist) on the same origin.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from app.api import routes_health, routes_runs, routes_sessions, routes_world
from app.api.errors import TraceError, install_error_handlers
from app.api.v2.routes import build_router as build_v2_router
from app.config import APP_VERSION, Settings, get_settings
from app.platform.ids import correlation_id
from app.platform.metrics import Registry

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
    metrics = Registry()
    app.state.metrics = metrics

    @app.middleware("http")
    async def correlate_and_measure(request: Request, call_next):
        cid = correlation_id(request.headers.get("x-correlation-id"))
        started = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Correlation-ID"] = cid
        template = _route_template(request)
        metrics.observe(
            request.method, template, response.status_code, time.perf_counter() - started
        )
        return response

    @app.get("/metrics", include_in_schema=False)
    def prometheus_metrics(
        settings: Annotated[Settings, Depends(get_settings)],
    ) -> PlainTextResponse:
        if not settings.trace_metrics_enabled:
            raise TraceError(404, "NOT_FOUND", "Metrics are disabled (TRACE_METRICS_ENABLED).")
        return PlainTextResponse(metrics.render(), media_type="text/plain; version=0.0.4")

    api = APIRouter(prefix=API_PREFIX)
    api.include_router(routes_health.router)
    api.include_router(routes_sessions.router)
    api.include_router(routes_world.router)
    api.include_router(routes_runs.router)
    api.include_router(build_v2_router())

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


def _route_template(request: Request) -> str:
    """Matched route as a template (/api/runs/{run_id}): bounded label values, no ids."""
    if request.scope.get("route") is None:
        return "unmatched"
    template = request.url.path
    for name, value in (request.scope.get("path_params") or {}).items():
        template = template.replace(f"/{value}", "/{" + name + "}", 1)
    return template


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
