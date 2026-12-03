"""Runs, run events, scenarios, benchmarks. Status: PLANNED.

Run lifecycle (see docs/api-contracts.md):
RECEIVED -> INTAKE -> IMPACT -> PROPOSING -> EVALUATING -> [REVISING] -> RANKING -> COMPLETED
Ambiguous text -> NEEDS_CLARIFICATION. Failure -> FAILED. Explicit cancel -> CANCELLED.

Events: GET /runs/{id}/events returns JSON (polling, `after_seq`) or, with
`Accept: text/event-stream`, an SSE stream (`id:` = seq, replay from Last-Event-ID).
Clients must use fetch-based SSE because native EventSource cannot send X-Trace-Session.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import COMMON_ERRORS, PLANNED, SessionHeader
from app.api.errors import not_implemented
from app.api.schemas import CreateRunRequest, RunAccepted, RunView
from app.domain.events import RunEvent
from app.domain.results import ScenarioDetail

router = APIRouter(tags=["runs"])


@router.post(
    "/runs",
    response_model=RunAccepted,
    status_code=202,
    responses={**PLANNED, **COMMON_ERRORS},
    summary="PLANNED: start a run from a structured incident or free text",
)
def create_run(body: CreateRunRequest, x_trace_session: SessionHeader) -> RunAccepted:
    raise not_implemented("SYS-05 + AI-05", "wassim + soultane")


@router.get(
    "/runs/{run_id}",
    response_model=RunView,
    responses={**PLANNED, **COMMON_ERRORS},
    summary="PLANNED: run status, baseline, candidates and recommendation",
)
def get_run(run_id: str, x_trace_session: SessionHeader) -> RunView:
    raise not_implemented("SYS-05", "wassim")


@router.get(
    "/runs/{run_id}/events",
    response_model=list[RunEvent],
    responses={**PLANNED, **COMMON_ERRORS},
    summary="PLANNED: run events (JSON polling with after_seq, or SSE)",
)
def get_run_events(
    run_id: str,
    x_trace_session: SessionHeader,
    after_seq: Annotated[int, Query(ge=0)] = 0,
) -> list[RunEvent]:
    raise not_implemented("SYS-05", "wassim")


@router.get(
    "/runs/{run_id}/scenarios/{scenario_id}",
    response_model=ScenarioDetail,
    responses={**PLANNED, **COMMON_ERRORS},
    summary="PLANNED: one scenario's timings, outcomes, overlay, evidence and violations",
)
def get_scenario(run_id: str, scenario_id: str, x_trace_session: SessionHeader) -> ScenarioDetail:
    raise not_implemented("SYS-05", "wassim")


@router.get(
    "/benchmarks/latest",
    responses=PLANNED,
    summary="PLANNED: latest real benchmark report JSON (AI-05)",
)
def latest_benchmark() -> dict[str, object]:
    raise not_implemented("AI-05 + SYS-05", "soultane + wassim")
