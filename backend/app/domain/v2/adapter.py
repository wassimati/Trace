"""Lossless v1 World <-> WorldSnapshotV2 adapter (ENG foundation).

* `world_to_snapshot` is exact: money is converted to integer cents and refused if a value
  has fractions of a cent, so v1 -> v2 -> v1 reproduces the original world (tested).
* `snapshot_to_world` projects a v2 snapshot onto the v1 engine input. It refuses snapshots
  the v1 engine cannot represent (real tenant data, non-EUR money, minutes beyond 48 h) and
  lists the v2-only details it ignores (kg, m³, temperature ranges, driving rules,
  timezones), so a caller can never mistake a v1 evaluation for a v2-aware one.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from app.domain.v2.common import Quantity
from app.domain.v2.snapshot import (
    CostModelV2,
    DriverV2,
    Lane,
    LegV2,
    ShipmentV2,
    Site,
    SourceWatermark,
    VehicleV2,
    WatermarkSource,
    WorldSnapshotV2,
)
from app.domain.world import (
    CostModel,
    Driver,
    Leg,
    Location,
    Shipment,
    TravelLink,
    Vehicle,
    World,
)

V1_MAX_MINUTE = 2880
_COST_TERMS = (
    "critical_late_base",
    "critical_late_per_min",
    "critical_unfulfilled",
    "standard_late_base",
    "standard_late_per_min",
    "standard_unfulfilled",
    "reassign",
    "transfer",
    "hold",
    "deadhead_per_km",
)


class NotV1Compatible(ValueError):
    def __init__(self, reasons: list[str]) -> None:
        super().__init__("; ".join(reasons))
        self.reasons = tuple(reasons)


def to_minor(amount: float, what: str) -> int:
    cents = round(amount * 100)
    if abs(amount * 100 - cents) > 1e-6:
        raise ValueError(f"{what}: {amount} has fractions of a cent")
    return cents


def from_minor(cents: int) -> float:
    return cents / 100


def world_to_snapshot(
    world: World,
    *,
    epoch: datetime,
    tenant_id: UUID | None = None,
    timezone: str = "Europe/Paris",
) -> WorldSnapshotV2:
    costs = CostModelV2(
        currency="EUR",
        **{t: to_minor(getattr(world.cost_model, f"{t}_eur"), t) for t in _COST_TERMS},
    )
    return WorldSnapshotV2(
        snapshot_id=world.world_id,
        revision=world.version,
        tenant_id=tenant_id,
        synthetic=world.synthetic,
        name=world.name,
        epoch=epoch,
        horizon_min=1440,
        sites=tuple(
            Site(
                id=loc.id,
                name=loc.name,
                kind=loc.kind,
                timezone=timezone,
                open_min=loc.open_min,
                close_min=loc.close_min,
            )
            for loc in world.locations
        ),
        lanes=tuple(
            Lane(
                origin=t.origin,
                destination=t.destination,
                travel_min=t.travel_min,
                distance_km=t.distance_km,
            )
            for t in world.travel
        ),
        vehicles=tuple(
            VehicleV2(
                id=v.id,
                type=v.type,
                capacity=Quantity(pallets=v.capacity_pallets),
                site_id=v.location,
                available_from=v.available_from,
                available_until=v.available_until,
                cost_per_km_minor=to_minor(v.cost_per_km, f"vehicle {v.id} cost_per_km"),
            )
            for v in world.vehicles
        ),
        drivers=tuple(
            DriverV2(
                id=d.id,
                name=d.name,
                home_site_id=d.initial_location,
                shift_start=d.shift_start,
                shift_end=d.shift_end,
                max_overtime_min=d.max_overtime_min,
                available=d.available,
            )
            for d in world.drivers
        ),
        legs=tuple(LegV2(**lg.model_dump()) for lg in world.legs),
        shipments=tuple(
            ShipmentV2(
                id=s.id,
                quantity=Quantity(pallets=s.pallets),
                requires_reefer=s.requires_reefer,
                priority=s.priority,
                deadline=s.deadline,
                leg_ids=s.leg_ids,
                customer_ref=s.customer,
            )
            for s in world.shipments
        ),
        rules=world.rules,
        costs=costs,
        watermarks=(
            SourceWatermark(
                source=WatermarkSource.SEED,
                name=f"v1:{world.world_id}@{world.version}",
                observed_at=epoch,
                record_count=len(world.vehicles) + len(world.legs) + len(world.shipments),
            ),
        ),
    )


@dataclass(frozen=True)
class V1Projection:
    world: World
    ignored: tuple[str, ...]
    """v2-only details the v1 engine does not model for this snapshot."""


def _blocking_reasons(s: WorldSnapshotV2) -> list[str]:
    reasons: list[str] = []
    if not s.synthetic:
        reasons.append("v1 engine accepts synthetic worlds only")
    if s.costs.currency != "EUR":
        reasons.append(f"v1 engine prices in EUR, snapshot uses {s.costs.currency}")
    minutes = [s.horizon_min]
    minutes += [x for site in s.sites for x in (site.open_min, site.close_min)]
    minutes += [x for v in s.vehicles for x in (v.available_from, v.available_until)]
    minutes += [x for d in s.drivers for x in (d.shift_start, d.shift_end)]
    minutes += [lg.planned_dep for lg in s.legs] + [sh.deadline for sh in s.shipments]
    if max(minutes) > V1_MAX_MINUTE:
        reasons.append(f"v1 engine models at most {V1_MAX_MINUTE} minutes")
    if any(lg.positioning_deadline is not None for lg in s.legs):
        reasons.append("v1 worlds have no positioning deadlines (ENG-07)")
    return reasons


def _ignored(s: WorldSnapshotV2) -> list[str]:
    ignored: list[str] = []
    if any(
        v.capacity.weight_kg is not None or v.capacity.volume_m3 is not None for v in s.vehicles
    ):
        ignored.append("vehicle kg/m3 capacity")
    if any(
        sh.quantity.weight_kg is not None or sh.quantity.volume_m3 is not None for sh in s.shipments
    ):
        ignored.append("shipment kg/m3")
    if any(sh.temperature is not None for sh in s.shipments):
        ignored.append("shipment temperature ranges (only requires_reefer is modelled)")
    if any(d.driving_rules is not None for d in s.drivers):
        ignored.append("driver driving-time rules")
    if len({site.timezone for site in s.sites}) > 1:
        ignored.append("per-site timezones")
    return ignored


def snapshot_to_world(s: WorldSnapshotV2) -> V1Projection:
    reasons = _blocking_reasons(s)
    if reasons:
        raise NotV1Compatible(reasons)
    world = World(
        world_id=s.snapshot_id,
        version=s.revision,
        name=s.name,
        locations=tuple(
            Location(id=x.id, name=x.name, kind=x.kind, open_min=x.open_min, close_min=x.close_min)
            for x in s.sites
        ),
        travel=tuple(
            TravelLink(
                origin=x.origin,
                destination=x.destination,
                travel_min=x.travel_min,
                distance_km=x.distance_km,
            )
            for x in s.lanes
        ),
        vehicles=tuple(
            Vehicle(
                id=v.id,
                type=v.type,
                capacity_pallets=v.capacity.pallets,
                location=v.site_id,
                available_from=v.available_from,
                available_until=v.available_until,
                cost_per_km=from_minor(v.cost_per_km_minor),
            )
            for v in s.vehicles
        ),
        drivers=tuple(
            Driver(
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
        legs=tuple(Leg(**lg.model_dump(exclude={"positioning_deadline"})) for lg in s.legs),
        shipments=tuple(
            Shipment(
                id=sh.id,
                pallets=sh.quantity.pallets,
                requires_reefer=sh.requires_reefer,
                priority=sh.priority,
                deadline=sh.deadline,
                leg_ids=sh.leg_ids,
                customer=sh.customer_ref,
            )
            for sh in s.shipments
        ),
        rules=s.rules,
        cost_model=CostModel(**{f"{t}_eur": from_minor(getattr(s.costs, t)) for t in _COST_TERMS}),
    )
    return V1Projection(world=world, ignored=tuple(_ignored(s)))
