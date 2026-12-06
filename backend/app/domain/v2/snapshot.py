"""WorldSnapshotV2: the immutable, hashable input of every analysis.

Design: docs/architecture/snapshot-v2.md.

Differences from v1 `World` (app/domain/world.py), which stays the engine-v1 input:
* belongs to a tenant (or to the anonymous demo when `tenant_id` is None);
* anchored in real time: `epoch` is the UTC instant of engine minute 0; `horizon_min` may
  exceed one day;
* sites carry an IANA timezone; money is integer minor units; loads carry kg/m³ and
  temperature ranges; drivers may carry a limited driving-rule profile;
* `watermarks` record how fresh each source was when the snapshot was compiled.

Shape is validated here. Referential and operational checks live in
app/domain/v2/validation.py and produce an ImportValidationReport (never an exception), so
imports can show every problem at once.
"""

from __future__ import annotations

import hashlib
import json
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator

from app.domain.v2.common import (
    CurrencyCode,
    EntityId,
    Quantity,
    TemperatureRange,
    UtcDatetime,
    V2Model,
)
from app.domain.world import LegKind, LocationKind, OperationalRules, Priority, VehicleType

EngineMinute = Annotated[int, Field(ge=0, le=20_160, strict=True)]
"""Integer minutes from the snapshot epoch (max 14 days)."""
Duration = Annotated[int, Field(ge=0, le=1440, strict=True)]
PositiveDuration = Annotated[int, Field(gt=0, le=1440, strict=True)]
MinorUnits = Annotated[int, Field(ge=0, strict=True)]

SCHEMA_VERSION: Literal[2] = 2


class Site(V2Model):
    id: EntityId
    name: str = Field(min_length=1, max_length=80)
    kind: LocationKind
    timezone: str = "Europe/Paris"
    """IANA timezone name, used for display and opening hours; engine time stays UTC-based."""
    open_min: EngineMinute = 0
    close_min: EngineMinute = 1440

    @field_validator("timezone")
    @classmethod
    def _tz(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"unknown IANA timezone {value!r}") from None
        return value


class Lane(V2Model):
    origin: EntityId
    destination: EntityId
    travel_min: PositiveDuration
    distance_km: Annotated[float, Field(ge=0, le=5000)]


class VehicleV2(V2Model):
    id: EntityId
    type: VehicleType
    capacity: Quantity
    site_id: EntityId
    available_from: EngineMinute = 0
    available_until: EngineMinute = 1440
    cost_per_km_minor: MinorUnits = 0


class DrivingRules(V2Model):
    """A LIMITED driving-time model (e.g. continuous driving before a break). It supports
    planning; it is not a legal compliance check and must never be presented as one."""

    jurisdiction: str = Field(min_length=2, max_length=16)
    max_continuous_driving_min: PositiveDuration = 270
    min_break_min: Duration = 45
    max_daily_driving_min: PositiveDuration = 540


class DriverV2(V2Model):
    id: EntityId
    name: str = Field(min_length=1, max_length=80)
    home_site_id: EntityId
    shift_start: EngineMinute
    shift_end: EngineMinute
    max_overtime_min: Duration = 0
    available: bool = True
    driving_rules: DrivingRules | None = None


class LegV2(V2Model):
    id: EntityId
    kind: LegKind = LegKind.SERVICE
    origin: EntityId
    destination: EntityId
    vehicle_id: EntityId
    driver_id: EntityId
    planned_dep: EngineMinute
    load_min: Duration
    travel_min: PositiveDuration
    unload_min: Duration
    shipment_ids: tuple[EntityId, ...] = ()
    positioning_deadline: EngineMinute | None = None
    """ENG-07 (proposal, docs/contracts/proposals/ENG-07-positioning-deadline.md): the minute by
    which this leg's vehicle must have finished it (unload end) at its destination, because of
    an obligation the snapshot does not model (e.g. a pickup or a next-day start there). Only
    on a leg that carries no shipments and is its vehicle's last leg in the snapshot; then
    the obligation is not represented anywhere else and missing it costs
    `costs.positioning_late_base + costs.positioning_late_per_min x minutes late`. None (the
    default) means the leg's arrival time has no stated value: no cost, whatever its delay."""


class ShipmentV2(V2Model):
    id: EntityId
    quantity: Quantity
    requires_reefer: bool
    temperature: TemperatureRange | None = None
    priority: Priority
    deadline: EngineMinute
    leg_ids: tuple[EntityId, ...] = Field(min_length=1)
    customer_ref: str | None = Field(default=None, max_length=80)


class CostModelV2(V2Model):
    """Same terms as v1 CostModel, in integer minor units of `currency`."""

    currency: CurrencyCode = "EUR"
    critical_late_base: MinorUnits = 50_000
    critical_late_per_min: MinorUnits = 2_000
    critical_unfulfilled: MinorUnits = 300_000
    standard_late_base: MinorUnits = 5_000
    standard_late_per_min: MinorUnits = 200
    standard_unfulfilled: MinorUnits = 40_000
    reassign: MinorUnits = 4_000
    transfer: MinorUnits = 2_500
    hold: MinorUnits = 0
    deadhead_per_km: MinorUnits = 120
    positioning_late_base: MinorUnits = 0
    """ENG-07: charged once per missed `LegV2.positioning_deadline` (modelled penalty)."""
    positioning_late_per_min: MinorUnits = 0
    """ENG-07: per minute a `positioning_deadline` is missed (modelled penalty)."""


class WatermarkSource(StrEnum):
    SEED = "SEED"
    MANUAL = "MANUAL"
    IMPORT = "IMPORT"
    INTEGRATION = "INTEGRATION"
    GENERATOR = "GENERATOR"


class SourceWatermark(V2Model):
    source: WatermarkSource
    name: str = Field(min_length=1, max_length=80)
    observed_at: UtcDatetime
    record_count: Annotated[int, Field(ge=0, strict=True)]


class WorldSnapshotV2(V2Model):
    schema_version: Literal[2] = SCHEMA_VERSION
    snapshot_id: EntityId
    revision: Annotated[int, Field(ge=1, strict=True)] = 1
    """Revision of this network's snapshot (v1 `World.version`)."""
    tenant_id: UUID | None = None
    """None only for the anonymous synthetic demo."""
    synthetic: bool
    name: str = Field(min_length=1, max_length=120)
    epoch: UtcDatetime
    horizon_min: Annotated[int, Field(gt=0, le=20_160, strict=True)] = 1440
    sites: tuple[Site, ...] = Field(min_length=1)
    lanes: tuple[Lane, ...] = ()
    vehicles: tuple[VehicleV2, ...] = ()
    drivers: tuple[DriverV2, ...] = ()
    legs: tuple[LegV2, ...] = ()
    shipments: tuple[ShipmentV2, ...] = ()
    rules: OperationalRules = OperationalRules()
    costs: CostModelV2 = CostModelV2()
    watermarks: tuple[SourceWatermark, ...] = ()

    @model_validator(mode="after")
    def _demo_is_synthetic(self) -> Self:
        if self.tenant_id is None and not self.synthetic:
            raise ValueError("a snapshot without a tenant must be synthetic (anonymous demo)")
        return self


# Fields added after the contract freeze (ENG-07). While they hold their default they are left
# out of the canonical form, so every snapshot that does not use them keeps the content hash
# it had before they existed (stored analyses and decisions name snapshots by that hash).
_ADDED_COST_FIELDS = {"positioning_late_base": 0, "positioning_late_per_min": 0}
_ADDED_LEG_FIELDS = {"positioning_deadline": None}


def canonical_data(snapshot: WorldSnapshotV2) -> dict:
    """JSON-mode dump with post-freeze additive fields left out while at their default (see
    `_ADDED_COST_FIELDS`). Used for the content hash and for committed fixture files."""
    data = snapshot.model_dump(mode="json")
    for key, default in _ADDED_COST_FIELDS.items():
        if data["costs"].get(key) == default:
            del data["costs"][key]
    for leg in data["legs"]:
        for key, default in _ADDED_LEG_FIELDS.items():
            if leg.get(key) == default:
                del leg[key]
    return data


def canonical_json(snapshot: WorldSnapshotV2) -> bytes:
    """Deterministic serialisation: sorted keys, no whitespace, UTF-8, JSON-mode values."""
    data = canonical_data(snapshot)
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def content_hash(snapshot: WorldSnapshotV2) -> str:
    """sha256 over the tenant scope and the canonical JSON. Identical content in two tenants
    gives two different hashes, so cache entries can never be shared across tenants."""
    scope = str(snapshot.tenant_id) if snapshot.tenant_id else "anonymous-demo"
    digest = hashlib.sha256()
    digest.update(scope.encode())
    digest.update(b"\n")
    digest.update(canonical_json(snapshot))
    return "sha256:" + digest.hexdigest()
