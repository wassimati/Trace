"""Incident contracts.

Status: INITIAL CONTRACT (SYS-01) — ready for team review.
The v1 run API accepts one incident type, a pre-departure VEHICLE_BREAKDOWN. The engine also
evaluates DRIVER_UNAVAILABLE, LEG_DELAY and SITE_DISRUPTION (ENG-04), members of `Incident`.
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


class DriverUnavailableIncident(Frozen):
    """A driver cannot work from `at` for `unavailable_min` minutes (ENG-04).

    Mirrors the pre-departure breakdown: the driver's legs (and the deadheads they would drive)
    that have not departed by `at` wait until the driver is back. `unavailable_min = None` means
    the driver is gone for the rest of the horizon: those legs are cancelled. A leg the driver
    has already driven out (departure <= `at`) is completed. The vehicle stays usable with
    another driver. Engine-internal: the v1 API keeps `VehicleBreakdownIncident`; v2 reaches
    this through `IncidentDraft(kind=DRIVER_UNAVAILABLE)`.
    """

    id: EntityId = "INC-1"
    type: Literal["DRIVER_UNAVAILABLE"] = "DRIVER_UNAVAILABLE"
    target_driver_id: EntityId
    at: Minute
    unavailable_min: PositiveDurationMin | None
    decision_time: Minute
    source_text: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _times(self) -> Self:
        if self.decision_time < self.at:
            raise ValueError("decision_time cannot be before the incident time")
        return self

    @property
    def available_again_at(self) -> int | None:
        return None if self.unavailable_min is None else self.at + self.unavailable_min


class _TimedIncident(Frozen):
    id: EntityId = "INC-1"
    at: Minute
    decision_time: Minute
    source_text: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _times(self) -> Self:
        if self.decision_time < self.at:
            raise ValueError("decision_time cannot be before the incident time")
        return self


class LegDelayIncident(_TimedIncident):
    """Leg `target_leg_id` arrives `delay_min` later than it otherwise would (ENG-04): an
    en-route delay such as traffic or a border wait. Its departure is unchanged; everything
    downstream (unloading, transfers, the vehicle's and driver's next legs) follows. The leg
    must not have arrived as planned by `at`. The duration is required: an unknown delay is
    analysed with a grid of durations, not guessed."""

    type: Literal["LEG_DELAY"] = "LEG_DELAY"
    target_leg_id: EntityId
    delay_min: PositiveDurationMin

    @property
    def available_again_at(self) -> int | None:
        return None


class SiteDisruptionIncident(_TimedIncident):
    """Site `target_site_id` cannot start loading or unloading from `at` for `closed_min`
    minutes (ENG-04). Activities already started continue; legs that would start loading
    there, or arrive and start unloading there, during the closure wait for the reopening.
    Empty repositioning (deadhead) moves are not handling and are not affected. The duration
    is required (see LegDelayIncident)."""

    type: Literal["SITE_DISRUPTION"] = "SITE_DISRUPTION"
    target_site_id: EntityId
    closed_min: PositiveDurationMin

    @property
    def available_again_at(self) -> int:
        return self.at + self.closed_min


Incident = (
    VehicleBreakdownIncident | DriverUnavailableIncident | LegDelayIncident | SiteDisruptionIncident
)
"""Incidents the engine evaluates. The v1 run API still accepts `VehicleBreakdownIncident` only."""


def broken_vehicle_id(incident: Incident) -> str | None:
    """The vehicle an incident takes out of service, or None (driver incidents)."""
    return incident.target_vehicle_id if isinstance(incident, VehicleBreakdownIncident) else None


def subject_id(incident: Incident) -> str:
    """The entity an incident is about (vehicle, driver, leg or site)."""
    if isinstance(incident, VehicleBreakdownIncident):
        return incident.target_vehicle_id
    if isinstance(incident, DriverUnavailableIncident):
        return incident.target_driver_id
    if isinstance(incident, LegDelayIncident):
        return incident.target_leg_id
    return incident.target_site_id


def absent_driver_id(incident: Incident) -> str | None:
    """The driver an incident takes out of service, or None (vehicle incidents)."""
    return incident.target_driver_id if isinstance(incident, DriverUnavailableIncident) else None


class ClarificationRequest(Frozen):
    """Returned by intake instead of an incident when the input is ambiguous."""

    question: str = Field(min_length=1, max_length=300)
    missing_fields: tuple[str, ...] = ()
    candidate_ids: tuple[EntityId, ...] = ()
    """Known entity IDs the operator may have meant (validated, never invented)."""
