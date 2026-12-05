"""Engine view of a WorldSnapshotV2. ENG-01.

The scheduling core reads a small, fixed set of world attributes (see `EngineWorld`). A v1
`World` already has them. `SnapshotWorld` exposes the same attributes, read directly from a
validated `WorldSnapshotV2`. It is not a v1 projection: horizons longer than the v1 day are
kept, money stays in integer minor units (via `MinorTariff`), and kg/m³ capacities are carried
for the capacity check. Nothing is copied through the lossy v1 adapter.

Built once per snapshot (`SnapshotWorld.of`), then reused for every evaluation of a search.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Protocol

from app.domain.v2.snapshot import WorldSnapshotV2, content_hash
from app.domain.world import LegKind, LocationKind, OperationalRules, Priority, VehicleType
from app.engine.money import MinorTariff


@dataclass(frozen=True, slots=True)
class SiteView:
    id: str
    name: str
    kind: LocationKind


@dataclass(frozen=True, slots=True)
class LinkView:
    origin: str
    destination: str
    travel_min: int
    distance_km: float


@dataclass(frozen=True, slots=True)
class VehicleView:
    id: str
    type: VehicleType
    capacity_pallets: int
    location: str
    available_from: int
    available_until: int
    capacity_kg: int | None = None
    capacity_m3: Decimal | None = None


@dataclass(frozen=True, slots=True)
class DriverView:
    id: str
    name: str
    initial_location: str
    shift_start: int
    shift_end: int
    max_overtime_min: int
    available: bool


@dataclass(frozen=True, slots=True)
class LegView:
    id: str
    kind: LegKind
    origin: str
    destination: str
    vehicle_id: str
    driver_id: str
    planned_dep: int
    load_min: int
    travel_min: int
    unload_min: int
    shipment_ids: tuple[str, ...]
    positioning_deadline: int | None = None  # ENG-07

    @property
    def planned_load_start(self) -> int:
        return self.planned_dep - self.load_min

    @property
    def planned_arrival(self) -> int:
        return self.planned_dep + self.travel_min

    @property
    def planned_unload_end(self) -> int:
        return self.planned_arrival + self.unload_min


@dataclass(frozen=True, slots=True)
class ShipmentView:
    id: str
    pallets: int
    requires_reefer: bool
    priority: Priority
    deadline: int
    leg_ids: tuple[str, ...]
    weight_kg: int | None = None
    volume_m3: Decimal | None = None


class EngineWorld(Protocol):
    """What the scheduling core reads. Satisfied by v1 `World` and by `SnapshotWorld`."""

    world_id: str
    version: int
    rules: OperationalRules

    @property
    def locations(self) -> tuple: ...
    @property
    def travel(self) -> tuple: ...
    @property
    def vehicles(self) -> tuple: ...
    @property
    def drivers(self) -> tuple: ...
    @property
    def legs(self) -> tuple: ...
    @property
    def shipments(self) -> tuple: ...


@dataclass(frozen=True)
class SnapshotWorld:
    """Immutable engine input compiled from one validated WorldSnapshotV2."""

    world_id: str
    version: int
    snapshot_hash: str
    currency: str
    horizon_min: int
    locations: tuple[SiteView, ...]
    travel: tuple[LinkView, ...]
    vehicles: tuple[VehicleView, ...]
    drivers: tuple[DriverView, ...]
    legs: tuple[LegView, ...]
    shipments: tuple[ShipmentView, ...]
    rules: OperationalRules
    tariff: MinorTariff
    _legs: Mapping[str, LegView] = field(repr=False, compare=False, default_factory=dict)
    _shipments: Mapping[str, ShipmentView] = field(repr=False, compare=False, default_factory=dict)
    _vehicles: Mapping[str, VehicleView] = field(repr=False, compare=False, default_factory=dict)

    @classmethod
    def of(cls, s: WorldSnapshotV2) -> SnapshotWorld:
        """Caller guarantees `validate_snapshot(s)` has no ERROR issue (see SnapshotEngine)."""
        vehicles = tuple(
            VehicleView(
                id=v.id,
                type=v.type,
                capacity_pallets=v.capacity.pallets,
                location=v.site_id,
                available_from=v.available_from,
                available_until=v.available_until,
                capacity_kg=v.capacity.weight_kg,
                capacity_m3=v.capacity.volume_m3,
            )
            for v in s.vehicles
        )
        legs = tuple(
            LegView(
                id=lg.id,
                kind=lg.kind,
                origin=lg.origin,
                destination=lg.destination,
                vehicle_id=lg.vehicle_id,
                driver_id=lg.driver_id,
                planned_dep=lg.planned_dep,
                load_min=lg.load_min,
                travel_min=lg.travel_min,
                unload_min=lg.unload_min,
                shipment_ids=lg.shipment_ids,
                positioning_deadline=lg.positioning_deadline,
            )
            for lg in s.legs
        )
        shipments = tuple(
            ShipmentView(
                id=sh.id,
                pallets=sh.quantity.pallets,
                requires_reefer=sh.requires_reefer,
                priority=sh.priority,
                deadline=sh.deadline,
                leg_ids=sh.leg_ids,
                weight_kg=sh.quantity.weight_kg,
                volume_m3=sh.quantity.volume_m3,
            )
            for sh in s.shipments
        )
        return cls(
            world_id=s.snapshot_id,
            version=s.revision,
            snapshot_hash=content_hash(s),
            currency=s.costs.currency,
            horizon_min=s.horizon_min,
            locations=tuple(SiteView(x.id, x.name, x.kind) for x in s.sites),
            travel=tuple(
                LinkView(x.origin, x.destination, x.travel_min, x.distance_km) for x in s.lanes
            ),
            vehicles=vehicles,
            drivers=tuple(
                DriverView(
                    id=d.id,
                    name=d.name,
                    initial_location=d.home_site_id,
                    shift_start=d.shift_start,
                    shift_end=d.shift_end,
                    max_overtime_min=d.max_overtime_min,
                    available=d.available,
                )
                for d in s.drivers
            ),
            legs=legs,
            shipments=shipments,
            rules=s.rules,
            tariff=MinorTariff(s.costs),
            _legs={x.id: x for x in legs},
            _shipments={x.id: x for x in shipments},
            _vehicles={x.id: x for x in vehicles},
        )

    def leg(self, leg_id: str) -> LegView:
        return self._legs[leg_id]

    def shipment(self, shipment_id: str) -> ShipmentView:
        return self._shipments[shipment_id]

    def vehicle(self, vehicle_id: str) -> VehicleView:
        return self._vehicles[vehicle_id]
