"""World snapshot contracts: locations, vehicles, drivers, legs, shipments and rules.

Status: INITIAL CONTRACT (SYS-01) — ready for team review. Field names here are the
single source of truth for the engine, the agents and the frontend (via OpenAPI).
Announce any change in the team channel and run `make contracts`.

Conventions
-----------
* Time: integer minutes from 00:00 of the single operating day (08:20 -> 500).
* IDs: explicit, human-readable strings ("T-07", "L-12", "SH-21").
* Snapshots are immutable (frozen models, tuple collections). A scenario is evaluated on
  its own fork; the engine must never mutate the base world in place.
* Dependency edges between legs carry a LIST of typed constraints. Two constraints on the
  same (source, target) pair must never overwrite each other.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

# --------------------------------------------------------------------------- primitives

EntityId = Annotated[
    str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$", strict=True)
]
"""Explicit identifier, e.g. "T-07", "L-12", "SH-21", "HUB-N"."""

Minute = Annotated[int, Field(ge=0, le=2880, strict=True)]
"""Minutes from 00:00 of the operating day. Up to 48h to allow late spill-over."""

DurationMin = Annotated[int, Field(ge=0, le=1440, strict=True)]
"""Non-negative duration in minutes."""

PositiveDurationMin = Annotated[int, Field(gt=0, le=1440, strict=True)]
"""Strictly positive duration in minutes."""


class Frozen(BaseModel):
    """Base for all immutable domain contracts."""

    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)


# --------------------------------------------------------------------------- enums


class LocationKind(StrEnum):
    HUB = "HUB"
    CUSTOMER = "CUSTOMER"


class VehicleType(StrEnum):
    DRY = "DRY"
    REEFER = "REEFER"


class LegKind(StrEnum):
    SERVICE = "SERVICE"
    DEADHEAD = "DEADHEAD"


class Priority(StrEnum):
    CRITICAL = "CRITICAL"
    STANDARD = "STANDARD"


class ConstraintType(StrEnum):
    """Causal dependency types between two legs. Only these propagate delay/eligibility."""

    VEHICLE_SEQUENCE = "VEHICLE_SEQUENCE"
    DRIVER_SEQUENCE = "DRIVER_SEQUENCE"
    TRANSFER = "TRANSFER"


# --------------------------------------------------------------------------- entities


class Location(Frozen):
    id: EntityId
    name: str = Field(min_length=1, max_length=80)
    kind: LocationKind
    open_min: Minute = 0
    close_min: Minute = 1440

    @model_validator(mode="after")
    def _window(self) -> Self:
        if self.close_min <= self.open_min:
            raise ValueError(f"location {self.id}: close_min must be after open_min")
        return self


class TravelLink(Frozen):
    """Directed travel time/distance between two locations."""

    origin: EntityId
    destination: EntityId
    travel_min: PositiveDurationMin
    distance_km: Annotated[float, Field(ge=0)]


class Vehicle(Frozen):
    id: EntityId
    type: VehicleType
    capacity_pallets: Annotated[int, Field(gt=0, le=60, strict=True)]
    location: EntityId
    """Physical location at the start of the operating day."""
    available_from: Minute = 0
    available_until: Minute = 1440
    cost_per_km: Annotated[float, Field(ge=0)] = 0.0


class Driver(Frozen):
    id: EntityId
    name: str = Field(min_length=1, max_length=80)
    initial_location: EntityId
    shift_start: Minute
    shift_end: Minute
    max_overtime_min: DurationMin = 0
    available: bool = True

    @model_validator(mode="after")
    def _shift(self) -> Self:
        if self.shift_end <= self.shift_start:
            raise ValueError(f"driver {self.id}: shift_end must be after shift_start")
        return self


class Leg(Frozen):
    """One planned vehicle movement. Loading starts at planned_dep - load_min."""

    id: EntityId
    kind: LegKind = LegKind.SERVICE
    origin: EntityId
    destination: EntityId
    vehicle_id: EntityId
    driver_id: EntityId
    planned_dep: Minute
    load_min: DurationMin
    travel_min: PositiveDurationMin
    unload_min: DurationMin
    shipment_ids: tuple[EntityId, ...] = ()

    @model_validator(mode="after")
    def _shape(self) -> Self:
        if self.origin == self.destination:
            raise ValueError(f"leg {self.id}: origin and destination must differ")
        if self.planned_dep < self.load_min:
            raise ValueError(f"leg {self.id}: loading would start before 00:00")
        if len(set(self.shipment_ids)) != len(self.shipment_ids):
            raise ValueError(f"leg {self.id}: duplicate shipment ids")
        if self.kind == LegKind.DEADHEAD and self.shipment_ids:
            raise ValueError(f"leg {self.id}: a DEADHEAD leg carries no shipments")
        return self

    @property
    def planned_load_start(self) -> int:
        return self.planned_dep - self.load_min

    @property
    def planned_arrival(self) -> int:
        return self.planned_dep + self.travel_min

    @property
    def planned_unload_end(self) -> int:
        return self.planned_arrival + self.unload_min


class Shipment(Frozen):
    id: EntityId
    pallets: Annotated[int, Field(gt=0, le=60, strict=True)]
    requires_reefer: bool
    priority: Priority
    deadline: Minute
    """Latest acceptable delivery time (= unload end of the final leg)."""
    leg_ids: tuple[EntityId, ...] = Field(min_length=1)
    """Ordered route. Consecutive legs connect at a hub via a TRANSFER."""
    customer: str | None = Field(default=None, max_length=80)
    """Context only; never used by the simulator."""


class OperationalRules(Frozen):
    """Fixed P0 operating assumptions (playbook p.5 and p.12)."""

    vehicle_turnaround_min: DurationMin = 10
    driver_gap_min: DurationMin = 5
    transfer_processing_min: DurationMin = 20
    max_hold_min: Annotated[int, Field(ge=0, le=60, strict=True)] = 60


class CostModel(Frozen):
    """Explicit synthetic objective (playbook p.7). EUR."""

    critical_late_base_eur: float = 500.0
    critical_late_per_min_eur: float = 20.0
    critical_unfulfilled_eur: float = 3000.0
    standard_late_base_eur: float = 50.0
    standard_late_per_min_eur: float = 2.0
    standard_unfulfilled_eur: float = 400.0
    reassign_eur: float = 40.0
    transfer_eur: float = 25.0
    hold_eur: float = 0.0
    deadhead_per_km_eur: float = 1.20


# --------------------------------------------------------------------------- world


class World(Frozen):
    """Immutable world snapshot. The simulator forks it per scenario."""

    world_id: EntityId
    version: Annotated[int, Field(ge=1, strict=True)] = 1
    name: str = Field(min_length=1, max_length=120)
    synthetic: Literal[True] = True
    """All TRACE data is synthetic. This flag cannot be set to false."""
    locations: tuple[Location, ...] = Field(min_length=1)
    travel: tuple[TravelLink, ...] = ()
    vehicles: tuple[Vehicle, ...] = ()
    drivers: tuple[Driver, ...] = ()
    legs: tuple[Leg, ...] = ()
    shipments: tuple[Shipment, ...] = ()
    rules: OperationalRules = OperationalRules()
    cost_model: CostModel = CostModel()

    @model_validator(mode="after")
    def _referential_integrity(self) -> Self:
        def ids(items: tuple[BaseModel, ...], kind: str) -> set[str]:
            seen: set[str] = set()
            for item in items:
                item_id = item.id  # type: ignore[attr-defined]
                if item_id in seen:
                    raise ValueError(f"duplicate {kind} id {item_id}")
                seen.add(item_id)
            return seen

        loc = ids(self.locations, "location")
        veh = ids(self.vehicles, "vehicle")
        drv = ids(self.drivers, "driver")
        leg = ids(self.legs, "leg")
        shp = ids(self.shipments, "shipment")

        pairs: set[tuple[str, str]] = set()
        for link in self.travel:
            for end in (link.origin, link.destination):
                if end not in loc:
                    raise ValueError(f"travel link references unknown location {end}")
            pair = (link.origin, link.destination)
            if pair in pairs:
                raise ValueError(f"duplicate travel link {pair}")
            pairs.add(pair)

        for v in self.vehicles:
            if v.location not in loc:
                raise ValueError(f"vehicle {v.id}: unknown location {v.location}")
        for d in self.drivers:
            if d.initial_location not in loc:
                raise ValueError(f"driver {d.id}: unknown location {d.initial_location}")

        legs_by_id = {lg.id: lg for lg in self.legs}
        for lg in self.legs:
            if lg.origin not in loc or lg.destination not in loc:
                raise ValueError(f"leg {lg.id}: unknown origin/destination")
            if lg.vehicle_id not in veh:
                raise ValueError(f"leg {lg.id}: unknown vehicle {lg.vehicle_id}")
            if lg.driver_id not in drv:
                raise ValueError(f"leg {lg.id}: unknown driver {lg.driver_id}")
            for sid in lg.shipment_ids:
                if sid not in shp:
                    raise ValueError(f"leg {lg.id}: unknown shipment {sid}")

        for s in self.shipments:
            for lid in s.leg_ids:
                if lid not in leg:
                    raise ValueError(f"shipment {s.id}: unknown leg {lid}")
                if s.id not in legs_by_id[lid].shipment_ids:
                    raise ValueError(f"shipment {s.id}: leg {lid} does not list it")
            for a, b in zip(s.leg_ids, s.leg_ids[1:], strict=False):
                if legs_by_id[a].destination != legs_by_id[b].origin:
                    raise ValueError(f"shipment {s.id}: route breaks between {a} and {b}")
        for lg in self.legs:
            for sid in lg.shipment_ids:
                ship = next(s for s in self.shipments if s.id == sid)
                if lg.id not in ship.leg_ids:
                    raise ValueError(f"leg {lg.id} carries {sid} but it is not on its route")
        return self

    # Convenience lookups (read-only).
    def vehicle(self, vehicle_id: str) -> Vehicle:
        return next(v for v in self.vehicles if v.id == vehicle_id)

    def leg(self, leg_id: str) -> Leg:
        return next(lg for lg in self.legs if lg.id == leg_id)

    def shipment(self, shipment_id: str) -> Shipment:
        return next(s for s in self.shipments if s.id == shipment_id)


# --------------------------------------------------------------------------- dependency graph


class DependencyConstraint(Frozen):
    """One typed causal constraint between two legs."""

    type: ConstraintType
    gap_min: DurationMin
    shipment_id: EntityId | None = None
    """Required for TRANSFER; forbidden otherwise."""
    resource_id: EntityId | None = None
    """Vehicle id for VEHICLE_SEQUENCE, driver id for DRIVER_SEQUENCE."""

    @model_validator(mode="after")
    def _shape(self) -> Self:
        if (self.type == ConstraintType.TRANSFER) != (self.shipment_id is not None):
            raise ValueError("shipment_id is required for TRANSFER and only for TRANSFER")
        return self


class DependencyEdge(Frozen):
    """Directed leg -> leg dependency with ALL simultaneous constraints preserved."""

    source: EntityId
    target: EntityId
    constraints: tuple[DependencyConstraint, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _no_duplicates(self) -> Self:
        if self.source == self.target:
            raise ValueError("a leg cannot depend on itself")
        keys = [(c.type, c.shipment_id, c.resource_id) for c in self.constraints]
        if len(set(keys)) != len(keys):
            raise ValueError("duplicate constraint on the same edge")
        return self
