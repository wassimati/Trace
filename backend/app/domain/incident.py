"""Incident contracts.

Status: INITIAL CONTRACT (SYS-01) — ready for team review.
P0 supports exactly one incident type: a pre-departure VEHICLE_BREAKDOWN.
Additional incident types are P1 and must be added as new members of a discriminated union.
"""

from __future__ import annotations

from typing import Literal, Self

from pydantic import Field, model_validator

from app.domain.world import EntityId, Frozen, Minute, PositiveDurationMin


class VehicleBreakdownIncident(Frozen):
    """A vehicle becomes unavailable at `at` for `repair_min` minutes.

    `repair_min = None` means the repair duration is unknown: the vehicle is treated as
    unavailable for the rest of the day, and intake should ask for clarification when the
    text implies a duration that could not be parsed.
    """

    id: EntityId = "INC-1"
    type: Literal["VEHICLE_BREAKDOWN"] = "VEHICLE_BREAKDOWN"
    target_vehicle_id: EntityId
    at: Minute
    repair_min: PositiveDurationMin | None
    decision_time: Minute
    source_text: str | None = Field(default=None, max_length=1000)
    """Original operator text, if the incident came from free-text intake."""

    @model_validator(mode="after")
    def _times(self) -> Self:
        if self.decision_time < self.at:
            raise ValueError("decision_time cannot be before the incident time")
        return self

    @property
    def available_again_at(self) -> int | None:
        return None if self.repair_min is None else self.at + self.repair_min


Incident = VehicleBreakdownIncident
"""Alias for the P0 incident union (single member for now)."""


class ClarificationRequest(Frozen):
    """Returned by intake instead of an incident when the input is ambiguous."""

    question: str = Field(min_length=1, max_length=300)
    missing_fields: tuple[str, ...] = ()
    candidate_ids: tuple[EntityId, ...] = ()
    """Known entity IDs the operator may have meant (validated, never invented)."""
