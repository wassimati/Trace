"""What the engine could not verify, and what a plan touches (ENG-06 approval policy).

Pure functions on a WorldSnapshotV2; no I/O.

`limitations(snapshot)` lists the snapshot details this engine version does not model, each
classified:

* `hard`: a safety/feasibility constraint that applies to this snapshot but is not checked
  (driving-time rules, temperature ranges, site opening hours). A plan evaluated on such a
  snapshot is **not verified** against it, so approval fails closed.
* not hard: a cost-model simplification (per-vehicle cost per km). It can bias the objective
  but cannot make an infeasible plan look feasible; it is recorded with the decision.

The classification is scoped to the whole snapshot, not to the legs a plan changes: a
constraint on an untouched leg can still be broken by knock-on delays, and the engine does
not track which constraints a delay could reach. Conservative on purpose (D-38).

`unchecked` loads (kg/m³ limits declared but load values missing, ENG-01 D-22) are always
hard: the limit exists and was not checked.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.actions import HoldDeparture, ReassignLegs, RecoveryPlan, TransferShipment
from app.domain.incident import (
    DriverUnavailableIncident,
    Incident,
    LegDelayIncident,
    SiteDisruptionIncident,
    VehicleBreakdownIncident,
)
from app.domain.v2.snapshot import WorldSnapshotV2


@dataclass(frozen=True)
class Limitation:
    code: str
    text: str
    hard: bool


def limitations(s: WorldSnapshotV2) -> tuple[Limitation, ...]:
    found = []
    if any(d.driving_rules is not None for d in s.drivers):
        found.append(Limitation("DRIVING_TIME_RULES", "driver driving-time rules", True))
    if any(sh.temperature is not None for sh in s.shipments):
        found.append(
            Limitation(
                "TEMPERATURE_RANGE",
                "shipment temperature ranges (vehicles declare no range; only requires_reefer "
                "is checked)",
                True,
            )
        )
    if any(site.open_min > 0 or site.close_min < s.horizon_min for site in s.sites):
        found.append(Limitation("SITE_OPENING_HOURS", "site opening hours", True))
    if any(v.cost_per_km_minor for v in s.vehicles):
        found.append(
            Limitation(
                "VEHICLE_COST_PER_KM",
                "per-vehicle cost per km (deadhead uses costs.deadhead_per_km)",
                False,
            )
        )
    return tuple(found)


def unverified_hard_constraints(
    s: WorldSnapshotV2, unchecked: tuple[str, ...] | list[str]
) -> list[dict[str, str]]:
    """Every applicable hard constraint the evaluation did not verify ([] = approvable)."""
    out = [{"code": x.code, "detail": x.text} for x in limitations(s) if x.hard]
    out += [{"code": "CAPACITY_VALUE_MISSING", "detail": u} for u in unchecked]
    return out


@dataclass(frozen=True)
class Reach:
    """What a plan can affect, from the snapshot alone (conservative over-approximation)."""

    vehicles: frozenset[str]
    drivers: frozenset[str]
    legs: frozenset[str]
    shipments: frozenset[str]
    sites: frozenset[str]

    def claims(self) -> list[str]:
        """Stable resource keys stored with an approved decision (D-39)."""
        return sorted(
            [f"vehicle:{x}" for x in self.vehicles]
            + [f"driver:{x}" for x in self.drivers]
            + [f"leg:{x}" for x in self.legs]
            + [f"shipment:{x}" for x in self.shipments]
        )


def plan_reach(s: WorldSnapshotV2, incident: Incident, plan: RecoveryPlan) -> Reach:
    """Legs: the incident's own legs (the broken vehicle's or absent driver's legs, the delayed
    leg, every leg loading or unloading at a disrupted site); every leg an action names; every
    leg the assigned vehicles and drivers already run (they are displaced); every leg that carries a
    shipment of those legs (connections a delay can break). Shipments on those legs. Sites:
    origin and destination of every reached leg, current site of every reached vehicle, home
    site of every reached driver. Even 'no action' reaches the incident's own legs."""
    vehicles = {v.id: v for v in s.vehicles}
    drivers = {d.id: d for d in s.drivers}
    vehicle_ids: set[str] = set()
    driver_ids: set[str] = set()
    named: set[str] = set()
    if isinstance(incident, VehicleBreakdownIncident):
        vehicle_ids.add(incident.target_vehicle_id)
    elif isinstance(incident, DriverUnavailableIncident):
        driver_ids.add(incident.target_driver_id)
    elif isinstance(incident, LegDelayIncident):
        named.add(incident.target_leg_id)
    else:
        site = incident.target_site_id
        named |= {lg.id for lg in s.legs if site in (lg.origin, lg.destination)}
    shipment_ids: set[str] = set()
    for action in plan.actions:
        if isinstance(action, ReassignLegs):
            named.update(action.leg_ids)
            vehicle_ids.add(action.vehicle_id)
            driver_ids.add(action.driver_id)
        elif isinstance(action, HoldDeparture):
            named.add(action.leg_id)
        elif isinstance(action, TransferShipment):
            named.update((action.from_leg, action.to_leg))
            shipment_ids.add(action.shipment_id)
    legs = {
        lg.id
        for lg in s.legs
        if lg.id in named or lg.vehicle_id in vehicle_ids or lg.driver_id in driver_ids
    }
    by_id = {lg.id: lg for lg in s.legs}
    for lid in legs:
        shipment_ids.update(by_id[lid].shipment_ids)
    legs |= {lg.id for lg in s.legs if shipment_ids & set(lg.shipment_ids)}
    for lid in legs:  # the incident vehicle's and drivers' legs bring their own crews
        driver_ids.add(by_id[lid].driver_id)
    sites: set[str] = set()
    for lid in legs:
        sites.update((by_id[lid].origin, by_id[lid].destination))
    sites |= {vehicles[v].site_id for v in vehicle_ids if v in vehicles}
    sites |= {drivers[d].home_site_id for d in driver_ids if d in drivers}
    if isinstance(incident, SiteDisruptionIncident):
        sites.add(incident.target_site_id)
    return Reach(
        frozenset(vehicle_ids),
        frozenset(driver_ids),
        frozenset(legs),
        frozenset(shipment_ids),
        frozenset(sites),
    )


def touched_sites(s: WorldSnapshotV2, incident: Incident, plan: RecoveryPlan) -> set[str]:
    """Sites a member must cover to approve the plan (see `plan_reach`)."""
    return set(plan_reach(s, incident, plan).sites)
