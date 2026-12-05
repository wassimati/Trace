"""Recovery action and plan contracts.

Status: INITIAL CONTRACT (SYS-01) — ready for team review.

P0 action types: REASSIGN_LEGS, TRANSFER_SHIPMENT, HOLD_DEPARTURE, NO_ACTION.
OUTSOURCE_SHIPMENT is P1 and intentionally absent.

These are *data*, never code. An LLM may only propose instances of these models; the
deterministic engine applies and validates them on an isolated fork of the world.
Static shape is validated here; feasibility (eligibility, capacity, location, timing,
departed legs, hold bounds vs. world rules) is validated by the engine and reported as
ConstraintViolation records, not exceptions.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from app.domain.world import EntityId, Frozen


class ReassignLegs(Frozen):
    """Move one or more not-yet-departed legs to another vehicle and driver.

    The engine inserts explicit DEADHEAD repositioning when the resource is elsewhere.
    """

    type: Literal["REASSIGN_LEGS"] = "REASSIGN_LEGS"
    leg_ids: tuple[EntityId, ...] = Field(min_length=1, max_length=4)
    vehicle_id: EntityId
    driver_id: EntityId

    @model_validator(mode="after")
    def _unique(self) -> Self:
        if len(set(self.leg_ids)) != len(self.leg_ids):
            raise ValueError("leg_ids must be unique")
        return self


class TransferShipment(Frozen):
    """Move a shipment from one leg of its route to an alternative leg."""

    type: Literal["TRANSFER_SHIPMENT"] = "TRANSFER_SHIPMENT"
    shipment_id: EntityId
    from_leg: EntityId
    to_leg: EntityId

    @model_validator(mode="after")
    def _distinct(self) -> Self:
        if self.from_leg == self.to_leg:
            raise ValueError("from_leg and to_leg must differ")
        return self


class HoldDeparture(Frozen):
    """Delay a leg's departure by 0-60 minutes (world.rules.max_hold_min may be lower)."""

    type: Literal["HOLD_DEPARTURE"] = "HOLD_DEPARTURE"
    leg_id: EntityId
    minutes: Annotated[int, Field(ge=0, le=60, strict=True)]


class NoAction(Frozen):
    """Apply the incident only; outcomes are still calculated."""

    type: Literal["NO_ACTION"] = "NO_ACTION"


RecoveryAction = Annotated[
    ReassignLegs | TransferShipment | HoldDeparture | NoAction,
    Field(discriminator="type"),
]


class PlanSource(StrEnum):
    NO_ACTION = "NO_ACTION"
    GREEDY = "GREEDY"
    SEARCH = "SEARCH"
    LLM = "LLM"
    OPERATOR = "OPERATOR"


class RecoveryPlan(Frozen):
    """An ordered list of typed actions with a stable candidate id."""

    id: EntityId
    source: PlanSource
    actions: tuple[RecoveryAction, ...] = Field(min_length=1, max_length=4)
    rationale: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def _no_action_alone(self) -> Self:
        has_noop = any(isinstance(a, NoAction) for a in self.actions)
        if has_noop and len(self.actions) > 1:
            raise ValueError("NO_ACTION cannot be combined with other actions")
        if (self.source == PlanSource.NO_ACTION) != has_noop:
            raise ValueError("source NO_ACTION must be used exactly for the NO_ACTION plan")
        return self
