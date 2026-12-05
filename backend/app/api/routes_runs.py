"""Runs, run events and scenarios. Ticket SYS-05 (+ AI-05 orchestrator).

Run lifecycle (see docs/api-contracts.md):
RECEIVED -> INTAKE -> IMPACT -> PROPOSING -> EVALUATING -> [REVISING] -> RANKING -> COMPLETED
Ambiguous text -> NEEDS_CLARIFICATION. Failure -> FAILED. Session reset -> CANCELLED.

Events: GET /runs/{id}/events returns JSON (polling, `after_seq`) or, with
`Accept: text/event-stream`, an SSE stream (`id:` = seq, replay from Last-Event-ID).
Clients must use fetch-based SSE because native EventSource cannot send X-Trace-Session.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import StreamingResponse

from app.api.deps import COMMON_ERRORS, Service, SessionHeader
from app.api.errors import ApiError, TraceError
from app.api.schemas import BenchmarkReport, CreateRunRequest, RunAccepted, RunView
from app.api.service import sse_frame
from app.config import Settings, get_settings
from app.domain.events import RunEvent
from app.domain.results import ScenarioDetail

router = APIRouter(tags=["runs"])

RATE = {429: {"model": ApiError, "description": "Run caps reached (RATE_LIMITED)"}}
POLL_S = 0.2
HEARTBEAT_S = 15.0


@router.post(
    "/runs",
    response_model=RunAccepted,
    status_code=202,
    responses={**COMMON_ERRORS, **RATE},
    summary="Start a run from a structured incident or free text",
)
async def create_run(
    body: CreateRunRequest, x_trace_session: SessionHeader, service: Service
) -> RunAccepted:
    view = await service.create_run(x_trace_session, body)
    return RunAccepted(run_id=view.run_id, status=view.status)


@router.get(
    "/runs/{run_id}",
    response_model=RunView,
    responses=COMMON_ERRORS,
    summary="Run status, baseline, candidates and recommendation",
)
def get_run(run_id: str, x_trace_session: SessionHeader, service: Service) -> RunView:
    return service.run(x_trace_session, run_id)


@router.get(
    "/runs/{run_id}/events",
    response_model=list[RunEvent],
    responses=COMMON_ERRORS,
    summary="Run events (JSON polling with after_seq, or SSE with Accept: text/event-stream)",
)
async def get_run_events(
    run_id: str,
    request: Request,
    x_trace_session: SessionHeader,
    service: Service,
    after_seq: Annotated[int, Query(ge=0)] = 0,
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
):
    service.run(x_trace_session, run_id)  # ownership check before anything streams
    if "text/event-stream" not in request.headers.get("accept", ""):
        return service.events(x_trace_session, run_id, after_seq)
    start = after_seq
    if last_event_id:
        if not last_event_id.isdigit():
            raise TraceError(422, "VALIDATION_ERROR", "Last-Event-ID must be a sequence number.")
        start = max(start, int(last_event_id))
    return StreamingResponse(
        _stream(service, x_trace_session, run_id, start, request),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _stream(service, session_id: str, run_id: str, after: int, request: Request):
    last_beat = time.monotonic()
    while True:
        try:
            view = service.run(session_id, run_id)
        except TraceError:  # session reset removed the run
            return
        events = service.events(session_id, run_id, after)
        for event in events:
            after = event.seq
            yield sse_frame(event)
        if service.is_terminal(view) and not events and after >= view.last_event_seq:
            return
        if await request.is_disconnected():
            return
        if time.monotonic() - last_beat > HEARTBEAT_S:
            last_beat = time.monotonic()
            yield ": keep-alive\n\n"
        await asyncio.sleep(POLL_S)


@router.get(
    "/runs/{run_id}/scenarios/{scenario_id}",
    response_model=ScenarioDetail,
    responses=COMMON_ERRORS,
    summary="One scenario's timings, outcomes, overlay, evidence and violations",
)
def get_scenario(
    run_id: str, scenario_id: str, x_trace_session: SessionHeader, service: Service
) -> ScenarioDetail:
    return service.scenario(x_trace_session, run_id, scenario_id)


@router.get(
    "/benchmarks/latest",
    response_model=BenchmarkReport,
    responses={404: {"model": ApiError, "description": "No benchmark has been run (NOT_FOUND)"}},
    summary="Latest real benchmark report (bench/run.py on the deterministic engine)",
)
def latest_benchmark(settings: Annotated[Settings, Depends(get_settings)]) -> BenchmarkReport:
    reports = sorted(settings.bench_dir.glob("*.json")) if settings.bench_dir.is_dir() else []
    for path in reversed(reports):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return BenchmarkReport.model_validate({**data, "run_id": path.stem})
        except (ValueError, TypeError):
            continue  # older report format or not an engine report: never served
    raise TraceError(
        404,
        "NOT_FOUND",
        "No benchmark results yet. Run: cd backend && uv run python ../bench/run.py",
    )
