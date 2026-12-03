"""Event contracts: simulation-clock evidence events and wall-clock run events.

Status: INITIAL CONTRACT (SYS-01/AI-05) — ready for team review.

* SimulationEvent: produced by the deterministic engine. `t` is simulation time in minutes
  (NOT wall-clock time). Each event may point at the upstream event that caused it, which
  is how causal paths and evidence IDs are built.
* RunEvent: produced by the orchestrator while a run progresses. Shown in the Trace panel.
  Only real steps are emitted — never fake progress, never private model reasoning.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import Field

from app.domain.world import EntityId, Frozen, Minute

DetailValue = int | float | str | bool | None


class SimulationEventType(StrEnum):
    INCIDENT_APPLIED = "INCIDENT_APPLIED"
    ACTION_APPLIED = "ACTION_APPLIED"
    VEHICLE_AVAILABLE = "VEHICLE_AVAILABLE"
    DEADHEAD_STARTED = "DEADHEAD_STARTED"
    LEG_LOADING_STARTED = "LEG_LOADING_STARTED"
    LEG_DEPARTED = "LEG_DEPARTED"
    LEG_ARRIVED = "LEG_ARRIVED"
    LEG_UNLOADED = "LEG_UNLOADED"
    LEG_CANCELLED = "LEG_CANCELLED"
    TRANSFER_READY = "TRANSFER_READY"
    CONNECTION_MISSED = "CONNECTION_MISSED"
    SHIPMENT_DELIVERED = "SHIPMENT_DELIVERED"
    SHIPMENT_UNFULFILLED = "SHIPMENT_UNFULFILLED"


class SimulationEvent(Frozen):
    id: EntityId
    """Evidence id, e.g. "ev-21". Stable for identical inputs."""
    t: Minute
    type: SimulationEventType
    entity_id: EntityId
    cause_event_id: EntityId | None = None
    detail: dict[str, DetailValue] = Field(default_factory=dict)
    """Small scalar facts (deadline, late_min, cutoff ...). Never a substitute for models."""


class RunStatus(StrEnum):
    RECEIVED = "RECEIVED"
    INTAKE = "INTAKE"
    NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"
    IMPACT = "IMPACT"
    PROPOSING = "PROPOSING"
    EVALUATING = "EVALUATING"
    REVISING = "REVISING"
    RANKING = "RANKING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


TERMINAL_RUN_STATUSES = frozenset(
    {RunStatus.NEEDS_CLARIFICATION, RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED}
)


class RunEventType(StrEnum):
    RUN_STARTED = "RUN_STARTED"
    INCIDENT_PARSED = "INCIDENT_PARSED"
    CLARIFICATION_REQUESTED = "CLARIFICATION_REQUESTED"
    IMPACT_COMPUTED = "IMPACT_COMPUTED"
    PLAN_PROPOSED = "PLAN_PROPOSED"
    PLAN_EVALUATED = "PLAN_EVALUATED"
    PLAN_REJECTED = "PLAN_REJECTED"
    REVISION_REQUESTED = "REVISION_REQUESTED"
    LLM_DEGRADED = "LLM_DEGRADED"
    RECOMMENDATION_READY = "RECOMMENDATION_READY"
    RUN_COMPLETED = "RUN_COMPLETED"
    RUN_FAILED = "RUN_FAILED"
    RUN_CANCELLED = "RUN_CANCELLED"


class RunEvent(Frozen):
    seq: Annotated[int, Field(ge=1, strict=True)]
    """Monotonic per run, starting at 1. Clients deduplicate on (run_id, seq)."""
    run_id: EntityId
    stage: RunStatus
    type: RunEventType
    summary: str = Field(max_length=300)
    refs: tuple[EntityId, ...] = ()
    """Related scenario, plan, entity or evidence ids."""
    at: datetime
    """Wall-clock timestamp (UTC) of the run step — not simulation time."""
