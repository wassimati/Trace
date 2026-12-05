"""Snapshot validation -> ImportValidationReport (every problem at once, never an exception).

Used by imports (TEN-*), snapshot compilation (PLT-*) and the v2 fixtures. Error codes are part
of the contract: tests and the UI match on `code`, never on `message`.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from pydantic import ValidationError

from app.domain.v2.integrations import (
    ImportValidationReport,
    IssueSeverity,
    ValidationIssue,
)
from app.domain.v2.snapshot import WorldSnapshotV2, content_hash
from app.domain.world import LegKind, VehicleType

E, W = IssueSeverity.ERROR, IssueSeverity.WARNING


class _Issues:
    def __init__(self) -> None:
        self.items: list[ValidationIssue] = []

    def add(self, code: str, sev: IssueSeverity, path: str, msg: str, entity: str | None = None):
        self.items.append(
            ValidationIssue(
                code=code, severity=sev, path=path[:120], entity_id=entity, message=msg[:300]
            )
        )


def _report(issues: _Issues, snapshot: WorldSnapshotV2 | None) -> ImportValidationReport:
    errors = sum(1 for i in issues.items if i.severity == E)
    counts = {}
    if snapshot is not None:
        counts = {
            k: len(getattr(snapshot, k))
            for k in ("sites", "lanes", "vehicles", "drivers", "legs", "shipments")
        }
    return ImportValidationReport(
        valid=errors == 0,
        errors=errors,
        warnings=len(issues.items) - errors,
        issues=tuple(issues.items),
        snapshot_hash=content_hash(snapshot) if snapshot is not None and errors == 0 else None,
        counts=counts,
    )


def validate_snapshot(data: dict[str, Any] | WorldSnapshotV2) -> ImportValidationReport:
    issues = _Issues()
    if isinstance(data, WorldSnapshotV2):
        snapshot = data
    else:
        try:
            snapshot = WorldSnapshotV2.model_validate(data)
        except ValidationError as exc:
            for err in exc.errors():
                path = ".".join(str(p) for p in err.get("loc", ()))
                issues.add("SCHEMA_INVALID", E, path, err.get("msg", "invalid value"))
            return _report(issues, None)
    _check(snapshot, issues)
    return _report(issues, snapshot)


def _ids(items, kind: str, field: str, issues: _Issues) -> set[str]:
    counts = Counter(x.id for x in items)
    for entity, n in counts.items():
        if n > 1:
            issues.add("DUPLICATE_ID", E, field, f"{kind} id {entity} appears {n} times", entity)
    return set(counts)


def _check(s: WorldSnapshotV2, issues: _Issues) -> None:
    sites = _ids(s.sites, "site", "sites", issues)
    vehicles = {v.id: v for v in s.vehicles}
    drivers = _ids(s.drivers, "driver", "drivers", issues)
    _ids(s.vehicles, "vehicle", "vehicles", issues)
    legs = {lg.id: lg for lg in s.legs}
    _ids(s.legs, "leg", "legs", issues)
    shipments = {sh.id: sh for sh in s.shipments}
    _ids(s.shipments, "shipment", "shipments", issues)

    for i, site in enumerate(s.sites):
        if site.close_min <= site.open_min:
            issues.add(
                "WINDOW_INVERTED", E, f"sites[{i}]", "close_min must be after open_min", site.id
            )

    lanes: dict[tuple[str, str], int] = {}
    for i, lane in enumerate(s.lanes):
        for end in (lane.origin, lane.destination):
            if end not in sites:
                issues.add("UNKNOWN_REFERENCE", E, f"lanes[{i}]", f"unknown site {end}")
        key = (lane.origin, lane.destination)
        if key in lanes:
            issues.add("DUPLICATE_LANE", E, f"lanes[{i}]", f"duplicate lane {key[0]}->{key[1]}")
        lanes[key] = lane.travel_min

    for i, v in enumerate(s.vehicles):
        if v.site_id not in sites:
            issues.add(
                "UNKNOWN_REFERENCE", E, f"vehicles[{i}].site_id", f"unknown site {v.site_id}", v.id
            )
        if v.available_until <= v.available_from:
            issues.add(
                "WINDOW_INVERTED",
                E,
                f"vehicles[{i}]",
                "available_until must be after available_from",
                v.id,
            )
        if v.capacity.pallets == 0:
            issues.add(
                "ZERO_CAPACITY",
                E,
                f"vehicles[{i}].capacity",
                "vehicle has no pallet capacity",
                v.id,
            )

    for i, d in enumerate(s.drivers):
        if d.home_site_id not in sites:
            issues.add(
                "UNKNOWN_REFERENCE",
                E,
                f"drivers[{i}].home_site_id",
                f"unknown site {d.home_site_id}",
                d.id,
            )
        if d.shift_end <= d.shift_start:
            issues.add(
                "WINDOW_INVERTED", E, f"drivers[{i}]", "shift_end must be after shift_start", d.id
            )

    for i, lg in enumerate(s.legs):
        p = f"legs[{i}]"
        if lg.origin == lg.destination:
            issues.add("LEG_SAME_ENDS", E, p, "origin and destination must differ", lg.id)
        for end in (lg.origin, lg.destination):
            if end not in sites:
                issues.add("UNKNOWN_REFERENCE", E, p, f"unknown site {end}", lg.id)
        if lg.vehicle_id not in vehicles:
            issues.add(
                "UNKNOWN_REFERENCE", E, f"{p}.vehicle_id", f"unknown vehicle {lg.vehicle_id}", lg.id
            )
        if lg.driver_id not in drivers:
            issues.add(
                "UNKNOWN_REFERENCE", E, f"{p}.driver_id", f"unknown driver {lg.driver_id}", lg.id
            )
        if lg.planned_dep < lg.load_min:
            issues.add("LOADING_BEFORE_EPOCH", E, p, "loading would start before the epoch", lg.id)
        if lg.kind == LegKind.DEADHEAD and lg.shipment_ids:
            issues.add(
                "DEADHEAD_WITH_SHIPMENTS", E, p, "a DEADHEAD leg carries no shipments", lg.id
            )
        if lg.planned_dep + lg.travel_min + lg.unload_min > s.horizon_min:
            issues.add("BEYOND_HORIZON", W, p, "leg ends after the snapshot horizon", lg.id)
        lane = lanes.get((lg.origin, lg.destination))
        if lane is None:
            issues.add("MISSING_LANE", W, p, f"no lane {lg.origin}->{lg.destination}", lg.id)
        elif lane != lg.travel_min:
            issues.add(
                "TRAVEL_MISMATCH", W, p, f"leg travel {lg.travel_min} min, lane {lane} min", lg.id
            )
        load = 0
        for sid in lg.shipment_ids:
            sh = shipments.get(sid)
            if sh is None:
                issues.add(
                    "UNKNOWN_REFERENCE", E, f"{p}.shipment_ids", f"unknown shipment {sid}", lg.id
                )
                continue
            load += sh.quantity.pallets
            if lg.id not in sh.leg_ids:
                issues.add(
                    "LEG_SHIPMENT_MISMATCH",
                    E,
                    p,
                    f"carries {sid} but it is not on its route",
                    lg.id,
                )
            veh = vehicles.get(lg.vehicle_id)
            if veh is not None and sh.requires_reefer and veh.type != VehicleType.REEFER:
                issues.add(
                    "REEFER_REQUIRED", E, p, f"{sid} needs a reefer, {veh.id} is {veh.type}", lg.id
                )
        veh = vehicles.get(lg.vehicle_id)
        if veh is not None and load > veh.capacity.pallets:
            issues.add(
                "CAPACITY_EXCEEDED",
                E,
                p,
                f"{load} pallets on {veh.id} (capacity {veh.capacity.pallets})",
                lg.id,
            )

    _check_positioning(s, issues)

    for i, sh in enumerate(s.shipments):
        p = f"shipments[{i}]"
        for lid in sh.leg_ids:
            leg = legs.get(lid)
            if leg is None:
                issues.add("UNKNOWN_REFERENCE", E, f"{p}.leg_ids", f"unknown leg {lid}", sh.id)
            elif sh.id not in leg.shipment_ids:
                issues.add("LEG_SHIPMENT_MISMATCH", E, p, f"leg {lid} does not list it", sh.id)
        for a, b in zip(sh.leg_ids, sh.leg_ids[1:], strict=False):
            if a in legs and b in legs and legs[a].destination != legs[b].origin:
                issues.add("ROUTE_BROKEN", E, p, f"route breaks between {a} and {b}", sh.id)
        if sh.deadline > s.horizon_min:
            issues.add("BEYOND_HORIZON", W, p, "deadline after the snapshot horizon", sh.id)


def _check_positioning(s: WorldSnapshotV2, issues: _Issues) -> None:
    """ENG-07 accounting boundary: a positioning deadline states an obligation the snapshot
    does not otherwise model. On a leg with cargo, or one followed by another leg of the same
    vehicle, the consequences of lateness are already priced (shipment lateness, propagated
    delays), so a deadline there would count them twice: refused."""
    last_leg: dict[str, tuple[int, str]] = {}
    for lg in s.legs:
        key = (lg.planned_dep, lg.id)
        if lg.vehicle_id not in last_leg or key > last_leg[lg.vehicle_id]:
            last_leg[lg.vehicle_id] = key
    for i, lg in enumerate(s.legs):
        if lg.positioning_deadline is None:
            continue
        p = f"legs[{i}].positioning_deadline"
        if lg.shipment_ids:
            issues.add(
                "POSITIONING_ON_LOADED_LEG",
                E,
                p,
                "a leg with shipments is priced by its shipments' deadlines",
                lg.id,
            )
        if last_leg[lg.vehicle_id][1] != lg.id:
            issues.add(
                "POSITIONING_NOT_LAST_LEG",
                E,
                p,
                f"{lg.vehicle_id} has a later leg; its consequences are already modelled",
                lg.id,
            )
        planned_end = lg.planned_dep + lg.travel_min + lg.unload_min
        if lg.positioning_deadline < planned_end:
            issues.add(
                "POSITIONING_BEFORE_PLAN",
                E,
                p,
                f"deadline {lg.positioning_deadline} is before the planned unload end "
                f"{planned_end}: the schedule itself would miss it",
                lg.id,
            )
        if lg.positioning_deadline > s.horizon_min:
            issues.add("BEYOND_HORIZON", E, p, "deadline after the snapshot horizon", lg.id)
