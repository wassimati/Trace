"""HTTP request/response models (API layer only; domain models live in app.domain).

Status: INITIAL CONTRACT (SYS-05) — ready for team review.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain.events import RunStatus
from app.domain.incident import ClarificationRequest, VehicleBreakdownIncident
from app.domain.results import Recommendation, ScenarioSummary
from app.domain.world import EntityId

SESSION_HEADER = "X-Trace-Session"


class ApiModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)


class HealthResponse(ApiModel):
    status: Literal["ok"]
    version: str
    phase: str
    environment: str
    llm_enabled: bool
    """True only if TRACE_LLM_ENABLED=true AND a key AND a model are configured."""
    engine_ready: bool
    """True when the deterministic engine (SYS-03) serves the API."""
    agents_ready: bool
    """True when the recovery orchestrator (AI-05) serves POST /api/runs."""


class SessionCreated(ApiModel):
    session_id: str = Field(min_length=16, max_length=128)
    """Random opaque token. Send it as the X-Trace-Session header on every call."""
    world_id: EntityId
    world_version: int


class RunMode(StrEnum):
    DETERMINISTIC = "DETERMINISTIC"
    HYBRID = "HYBRID"


class CreateRunRequest(ApiModel):
    """Exactly one of `incident` (structured) or `incident_text` (free text)."""

    incident: VehicleBreakdownIncident | None = None
    incident_text: str | None = Field(default=None, min_length=3, max_length=1000)
    mode: RunMode = RunMode.DETERMINISTIC
    idempotency_key: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        if (self.incident is None) == (self.incident_text is None):
            raise ValueError("provide exactly one of incident or incident_text")
        return self


class RunAccepted(ApiModel):
    run_id: EntityId
    status: RunStatus


class LlmUsage(ApiModel):
    llm_calls: Annotated[int, Field(ge=0)] = 0
    input_tokens: Annotated[int, Field(ge=0)] = 0
    output_tokens: Annotated[int, Field(ge=0)] = 0
    simulations: Annotated[int, Field(ge=0)] = 0


class RunView(ApiModel):
    run_id: EntityId
    session_id: str
    world_id: EntityId
    world_version: int
    status: RunStatus
    mode: RunMode
    llm_degraded: bool = False
    """True when the LLM was requested but unavailable; deterministic proposals were used."""
    incident: VehicleBreakdownIncident | None = None
    clarification: ClarificationRequest | None = None
    baseline: ScenarioSummary | None = None
    candidates: tuple[ScenarioSummary, ...] = ()
    recommendation: Recommendation | None = None
    usage: LlmUsage = LlmUsage()
    last_event_seq: Annotated[int, Field(ge=0)] = 0
    error: str | None = None
    created_at: datetime
    updated_at: datetime


class SessionReset(ApiModel):
    session_id: str
    world_version: int


class BenchmarkMeta(ApiModel):
    """How a benchmark report was produced (bench/run.py)."""

    run_id: str
    created_at: datetime
    duration_ms: int
    mode: RunMode
    engine_version: str
    app_version: str
    git_commit: str | None = None
    world_id: str
    world_version: int
    case_count: int
    seed: int | None = None
    """Null: every compared approach is deterministic."""
    search_budgets: dict[str, dict[str, int]]
    python: str


class BenchmarkReport(ApiModel):
    """Latest real benchmark run. Only reports produced by the deterministic engine are served.

    `cases[case][approach]` holds ScenarioMetrics fields plus `feasible`, `simulations` and
    `ms`, or `{"result": "no feasible plan"}`. Approaches: no_action, greedy, search,
    search_expanded and, for HYBRID runs only, llm.
    """

    run_id: str
    """File name of the report (UTC start time), e.g. 20261204T231419Z."""
    origin: Literal["ENGINE"]
    model: str | None = None
    """Gemini model id for HYBRID runs (the `llm` approach); null for deterministic runs."""
    meta: BenchmarkMeta | None = None
    """Run metadata; null for reports written before bench/run.py recorded it."""
    cases: dict[str, dict[str, dict[str, Any]]]
    intake: dict[str, dict[str, Any]]
