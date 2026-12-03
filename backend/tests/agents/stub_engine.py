"""Small test double that computes timings for the mini fixture so ranking and search can be
tested before SYS-03. NOT the engine: results are labelled FAKE_ENGINE and must never be
used for the demo, README, benchmark or golden files. Delete once the real engine lands."""

from __future__ import annotations

import hashlib

from app.domain.actions import HoldDeparture, ReassignLegs, TransferShipment
from app.domain.results import (
    ConstraintViolation,
    ResultOrigin,
    ScenarioMetrics,
    ShipmentOutcome,
    ShipmentStatus,
    SimulationResult,
    ViolationCode,
)
from app.domain.world import Priority, VehicleType
from app.recovery.fake_engine import FakeEngine
from app.recovery.ports import UnknownEntityError


class StubEngine(FakeEngine):
    def evaluate(self, world, incident, plan):
        legs = {lg.id: lg.model_dump() for lg in world.legs}
        routes = {s.id: list(s.leg_ids) for s in world.shipments}
        vehicles = {v.id: v for v in world.vehicles}
        drivers = {d.id: d for d in world.drivers}
        rules, cm = world.rules, world.cost_model
        if incident.target_vehicle_id not in vehicles:
            raise UnknownEntityError("vehicle", incident.target_vehicle_id)
        bad: list[ViolationCode] = []
        cost = 0.0

        def departed(i):
            return legs[i]["planned_dep"] - legs[i]["load_min"] < incident.decision_time

        def result(outcomes=(), penalty=0.0):
            codes = tuple(ConstraintViolation(code=c, message=c.value) for c in bad)
            count = {s: sum(o.status == s for o in outcomes) for s in ShipmentStatus}
            digest = hashlib.sha256(
                (incident.model_dump_json() + plan.model_dump_json()).encode()
            ).hexdigest()[:16]
            return SimulationResult(
                scenario_id=f"stub-{digest}",
                plan_id=plan.id,
                source=plan.source,
                origin=ResultOrigin.FAKE_ENGINE,
                world_id=world.world_id,
                world_version=world.version,
                feasible=not bad,
                violations=codes,
                shipment_outcomes=tuple(outcomes),
                state_hash=digest,
                metrics=ScenarioMetrics(
                    objective_eur=round(cost + penalty, 2),
                    action_cost_eur=round(cost, 2),
                    penalty_eur=penalty,
                    on_time=count[ShipmentStatus.DELIVERED_ON_TIME],
                    late=count[ShipmentStatus.DELIVERED_LATE],
                    unfulfilled=count[ShipmentStatus.UNFULFILLED],
                    critical_breaches=sum(
                        o.priority == Priority.CRITICAL
                        and o.status != ShipmentStatus.DELIVERED_ON_TIME
                        for o in outcomes
                    ),
                    hard_violations=len(bad),
                ),
            )

        held = set()
        for a in plan.actions:
            if isinstance(a, ReassignLegs):
                if (
                    a.vehicle_id not in vehicles
                    or a.driver_id not in drivers
                    or any(i not in legs for i in a.leg_ids)
                ):
                    bad.append(ViolationCode.UNKNOWN_ENTITY)
                    continue
                for i in a.leg_ids:
                    if departed(i):
                        bad.append(ViolationCode.ALREADY_DEPARTED)
                    legs[i].update(vehicle_id=a.vehicle_id, driver_id=a.driver_id)
                cost += cm.reassign_eur
            elif isinstance(a, TransferShipment):
                s, f, t = a.shipment_id, a.from_leg, a.to_leg
                if s not in routes or f not in routes[s] or t not in legs:
                    bad.append(ViolationCode.UNKNOWN_ENTITY)
                    continue
                if (legs[f]["origin"], legs[f]["destination"]) != (
                    legs[t]["origin"],
                    legs[t]["destination"],
                ):
                    bad.append(ViolationCode.ROUTE_DISCONTINUITY)
                    continue
                if departed(f) or departed(t):
                    bad.append(ViolationCode.ALREADY_DEPARTED)
                legs[f]["shipment_ids"] = tuple(x for x in legs[f]["shipment_ids"] if x != s)
                legs[t]["shipment_ids"] = (*legs[t]["shipment_ids"], s)
                routes[s][routes[s].index(f)] = t
                cost += cm.transfer_eur
            elif isinstance(a, HoldDeparture):
                if a.leg_id not in legs or a.leg_id in held or a.minutes > rules.max_hold_min:
                    bad.append(ViolationCode.HOLD_OUT_OF_BOUNDS)
                    continue
                held.add(a.leg_id)
                if departed(a.leg_id):
                    bad.append(ViolationCode.ALREADY_DEPARTED)
                legs[a.leg_id]["planned_dep"] += a.minutes
                cost += cm.hold_eur
        if bad:
            return result()

        vstate = {v.id: (v.location, v.available_from) for v in world.vehicles}
        dstate = {d.id: (d.initial_location, d.shift_start) for d in world.drivers}
        last_driver, times, km = {}, {}, 0.0
        for lg in sorted(legs.values(), key=lambda x: (world.leg(x["id"]).planned_dep, x["id"])):
            v, d = vehicles[lg["vehicle_id"]], drivers[lg["driver_id"]]
            cargo = [world.shipment(s) for s in lg["shipment_ids"]]
            if v.type != VehicleType.REEFER and any(s.requires_reefer for s in cargo):
                bad.append(ViolationCode.REEFER_REQUIRED)
            if sum(s.pallets for s in cargo) > v.capacity_pallets:
                bad.append(ViolationCode.CAPACITY_EXCEEDED)
            place, free = vstate[v.id]
            if place != lg["origin"]:  # FX-10 deadhead by the previous driver, FX-12
                link = next(
                    (x for x in world.travel if (x.origin, x.destination) == (place, lg["origin"])),
                    None,
                )
                prev = last_driver.get(v.id)
                if not link or not prev:
                    bad.append(ViolationCode.LOCATION_MISMATCH)
                    continue
                free = max(free, dstate[prev][1]) + link.travel_min
                if free > drivers[prev].shift_end:
                    bad.append(ViolationCode.DRIVER_SHIFT_EXCEEDED)
                dstate[prev] = (lg["origin"], free + rules.driver_gap_min)
                km += link.distance_km
            where, dfree = dstate[d.id]
            if where != lg["origin"]:
                bad.append(ViolationCode.LOCATION_MISMATCH)
                continue
            start = max(lg["planned_dep"] - lg["load_min"], free, dfree)
            if v.id == incident.target_vehicle_id and start + lg["load_min"] > incident.at:
                if incident.repair_min is None:
                    continue
                start = max(start, incident.at + incident.repair_min)
            end = start + lg["load_min"] + lg["travel_min"] + lg["unload_min"]
            if v.id != incident.target_vehicle_id and end > v.available_until:
                bad.append(ViolationCode.VEHICLE_UNAVAILABLE)
            if end > d.shift_end:
                bad.append(ViolationCode.DRIVER_SHIFT_EXCEEDED)
            times[lg["id"]] = (start, end)
            vstate[v.id] = (lg["destination"], end + rules.vehicle_turnaround_min)
            dstate[d.id] = (lg["destination"], end + rules.driver_gap_min)
            last_driver[v.id] = d.id
        if bad:
            return result()

        outcomes, penalty = [], 0.0
        for s in sorted(world.shipments, key=lambda s: s.id):
            ready, done = 0, True
            for i in routes[s.id]:
                if i not in times or times[i][0] < ready:
                    done = False
                    break
                ready = times[i][1] + rules.transfer_processing_min
            crit = s.priority == Priority.CRITICAL
            end = times[routes[s.id][-1]][1] if done else None
            late = max(0, end - s.deadline) if done else 0
            if not done:
                status = ShipmentStatus.UNFULFILLED
                fee = cm.critical_unfulfilled_eur if crit else cm.standard_unfulfilled_eur
            elif late:
                status = ShipmentStatus.DELIVERED_LATE
                fee = (
                    (cm.critical_late_base_eur + cm.critical_late_per_min_eur * late)
                    if crit
                    else (cm.standard_late_base_eur + cm.standard_late_per_min_eur * late)
                )
            else:
                status, fee = ShipmentStatus.DELIVERED_ON_TIME, 0.0
            penalty += fee
            outcomes.append(
                ShipmentOutcome(
                    shipment_id=s.id,
                    priority=s.priority,
                    status=status,
                    deadline=s.deadline,
                    delivered_at=end,
                    late_min=late,
                    penalty_eur=fee,
                )
            )
        cost += km * cm.deadhead_per_km_eur
        return result(outcomes, penalty)
