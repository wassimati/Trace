"""FastAPI application factory. Owner: Wassim (OPS-01 / SYS-05).

Development: `uv run uvicorn app.main:app --reload --port 8000` (from backend/).
Production: the same app also serves the built SPA (web/dist) on the same origin.
"""

from __future__ import annotations

import logging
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
from app.integrations.runner import ProviderRunner
from app.integrations.store import InMemoryProviderStore
from app.platform import tracing
from app.platform.errors import TraceDomainError
from app.platform.ids import correlation_id
from app.platform.metrics import CONTENT_TYPE, Registry, token_ok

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
    tracing.configure("trace-api", get_settings().trace_otel_enabled)
    # PLT-09: process-local provider store (D-73). Nothing refreshes it yet (no scheduler):
    # fuel FR answers 503 PROVIDER_UNAVAILABLE and its status UNCONFIGURED until a refresh.
    app.state.providers = ProviderRunner(InMemoryProviderStore())

    @app.middleware("http")
    async def correlate_and_measure(request: Request, call_next):
        cid = correlation_id(request.headers.get("x-correlation-id"))
        started = time.perf_counter()
        with tracing.span(
            f"{request.method} request",
            server=True,
            carrier=request.headers,
            http__request__method=request.method,
            trace__correlation_id=cid,
        ) as span:
            response = await call_next(request)
            template = _route_template(request)
            span.rename(f"{request.method} {template}")
            span.set(http__route=template, http__response__status_code=response.status_code)
        response.headers["X-Correlation-ID"] = cid
        metrics.observe(
            request.method, template, response.status_code, time.perf_counter() - started
        )
        return response

    @app.get("/metrics", include_in_schema=False)
    def prometheus_metrics(
        request: Request,
        settings: Annotated[Settings, Depends(get_settings)],
    ) -> PlainTextResponse:
        if not settings.trace_metrics_enabled:
            raise TraceError(404, "NOT_FOUND", "Metrics are disabled (TRACE_METRICS_ENABLED).")
        token = settings.trace_metrics_token
        if token is not None and not token_ok(
            request.headers.get("authorization"), token.get_secret_value()
        ):
            return PlainTextResponse(
                "unauthorized\n", status_code=401, headers={"WWW-Authenticate": "Bearer"}
            )
        body = metrics.render() + _demo_metrics(app) + _job_metrics(settings)
        body += _ai_metrics(settings)
        return PlainTextResponse(body, media_type=CONTENT_TYPE)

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


def _demo_metrics(app: FastAPI) -> str:
    """Scrape-time gauges of the demo (v1) store: active runs and the durable daily LLM call
    counter (calls reserved before contacting the provider, app.persistence.quota). Only
    services this process already created are read; none is created for a scrape."""
    from app.platform.metrics import render_gauges

    services = list(getattr(app.state, "trace_services", {}).values())
    if not services:
        return ""
    try:
        active = sum(s.repo.active_runs() for s in services)
        used = sum(s.daily.used_today for s in services)
    except Exception:
        logging.getLogger("trace.api").warning("demo metrics unavailable")
        return ""
    limit = services[0].settings.trace_daily_llm_call_limit
    return (
        render_gauges("trace_demo_runs_active", "Demo runs not yet finished.", [({}, active)])
        + render_gauges(
            "trace_llm_calls_reserved_today",
            "LLM calls reserved today (UTC) against the daily cap (demo store).",
            [({}, used)],
        )
        + render_gauges(
            "trace_llm_daily_call_limit",
            "Configured daily LLM call cap (TRACE_DAILY_LLM_CALL_LIMIT; 0 = no LLM calls).",
            [({}, limit)],
        )
    )


def _ai_metrics(settings: Settings) -> str:
    """AI request metrics of this process, plus the shared daily budget read from PostgreSQL
    (the authoritative consumption of every process, D-90). Never fails the scrape."""
    from app.platform.ai_metrics import AI

    text = AI.render()
    lines = [
        "# HELP trace_llm_budget_limit Configured model requests per UTC day (all processes).",
        "# TYPE trace_llm_budget_limit gauge",
        f"trace_llm_budget_limit {settings.trace_daily_llm_call_limit}",
    ]
    if settings.trace_database_url is not None:
        try:
            from app.platform.llm_budget import shared_engine, used_today

            used = used_today(shared_engine(settings))
            lines += [
                "# HELP trace_llm_budget_used_today Model requests reserved today (UTC), all"
                " processes (PostgreSQL trace_llm_take).",
                "# TYPE trace_llm_budget_used_today gauge",
                f"trace_llm_budget_used_today {used}",
            ]
        except Exception:  # database down or migration 0011 missing: no budget gauge
            logging.getLogger("trace.api").warning("llm budget metrics unavailable")
    return text + "\n".join(lines) + "\n"


def _job_metrics(settings: Settings) -> str:
    from app.api.v2.context import platform_engine
    from app.api.v2.jobs_api import job_metrics

    engine = None
    if settings.trace_feature_api_v2 and settings.trace_database_url is not None:
        try:
            engine = platform_engine(settings)
        except TraceDomainError:  # platform dependencies missing: no queue metrics
            engine = None
    try:
        return job_metrics(engine)
    except Exception:  # metrics must never fail the scrape because the database is down
        logging.getLogger("trace.api").warning("job metrics unavailable")
        return job_metrics(None) + "# TYPE trace_job_metrics_up gauge\ntrace_job_metrics_up 0\n"
