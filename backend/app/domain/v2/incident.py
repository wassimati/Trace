"""IncidentDraft: what intake (human form or AI) proposes before it becomes a typed incident.

The v1 engine accepts `VehicleBreakdownIncident` only. Other kinds are part of the contract so
intake and the UI can represent them, but analysing them is engine-v2 work (ENG-* tickets).
`ClarificationRequest` is the v1 contract, reused unchanged.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import Field

from app.domain.incident import ClarificationRequest
from app.domain.v2.common import EntityId, UtcDatetime, V2Model

__all__ = ["ClarificationRequest", "IncidentDraft", "IncidentKind"]


class IncidentKind(StrEnum):
    VEHICLE_BREAKDOWN = "VEHICLE_BREAKDOWN"
    DRIVER_UNAVAILABLE = "DRIVER_UNAVAILABLE"
    SITE_DISRUPTION = "SITE_DISRUPTION"
    LEG_DELAY = "LEG_DELAY"


class IncidentDraft(V2Model):
    kind: IncidentKind
    subject_id: EntityId
    """Vehicle, driver, site or leg id in the referenced snapshot."""
    snapshot_id: EntityId
    at_min: Annotated[int, Field(ge=0, le=20_160, strict=True)]
    expected_duration_min: Annotated[int, Field(gt=0, le=1440, strict=True)] | None = None
    """None = unknown; analyses then use a grid of durations (RobustnessReport)."""
    reported_at: UtcDatetime
    source_text: str | None = Field(default=None, max_length=2000)
    proposed_by: str = Field(pattern=r"^(HUMAN|AI_INTAKE|INTEGRATION)$")
    missing_fields: tuple[str, ...] = ()
