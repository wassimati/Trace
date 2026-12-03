"""HTTP request/response models (API layer only; domain models live in app.domain).

Status: INITIAL CONTRACT (SYS-05) — ready for team review.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal, Self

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
    """False until the deterministic engine (SYS-03) is wired into the API."""
    agents_ready: bool
    """False until the orchestrator (AI-05) is wired into the API."""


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
