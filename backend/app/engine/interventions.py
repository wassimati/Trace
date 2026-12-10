"""Apply typed RecoveryActions to an isolated working copy of the world. Ticket SYS-03.

The base `World` is frozen and never touched: every scenario gets its own `WorkingState`
(plain dataclasses) built here. Problems are returned as ConstraintViolation records
(`action_index` = 0-based position of the offending action in the plan), never raised.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.domain.actions import HoldDeparture, NoAction, ReassignLegs, RecoveryPlan, TransferShipment
from app.domain.incident import Incident, absent_driver_id, broken_vehicle_id
from app.domain.results import ConstraintViolation, ViolationCode
from app.domain.world import LegKind, World
from app.engine.money import Amount, EuroTariff, Tariff
from app.engine.snapshot_input import SnapshotWorld


@dataclass
class WorkingLeg:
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
    shipment_ids: list[str]
    hold_min: int = 0
    hold_action: int | None = None
    reassigned_by: int | None = None
    """Index of the REASSIGN_LEGS action that set this leg's vehicle/driver."""
    cargo_added_by: int | None = None
    """Index of the last TRANSFER_SHIPMENT that moved cargo onto this leg."""

    @property
    def planned_load_start(self) -> int:
        return self.planned_dep - self.load_min

    @property
    def planned_unload_end(self) -> int:
        return self.planned_dep + self.travel_min + self.unload_min


@dataclass
class AppliedAction:
    index: int
    type: str
    entity_id: str
    detail: dict[str, int | str]


@dataclass
class WorkingState:
    legs: dict[str, WorkingLeg]
    routes: dict[str, list[str]]
    applied: list[AppliedAction] = field(default_factory=list)
    action_cost: Amount = 0.0
    """Accumulated action cost in the tariff's unit (float EUR for v1, minor units for v2)."""
    violations: list[ConstraintViolation] = field(default_factory=list)

    def violate(
        self, code: ViolationCode, message: str, ids: tuple[str, ...] = (), index: int | None = None
    ) -> None:
        self.violations.append(
            ConstraintViolation(
                code=code, message=message[:300], entity_ids=ids, action_index=index
            )
        )


def tariff_of(world) -> Tariff:
    """The input's own tariff (SnapshotWorld) or the historical v1 euro tariff."""
    return world.tariff if isinstance(world, SnapshotWorld) else EuroTariff(world.cost_model)


def fork(world: World) -> WorkingState:
    """Mutable copy of the parts of the world that actions may change."""
    legs = {
        lg.id: WorkingLeg(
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
            shipment_ids=list(lg.shipment_ids),
        )
        for lg in world.legs
    }
    routes = {s.id: list(s.leg_ids) for s in world.shipments}
    return WorkingState(legs=legs, routes=routes, action_cost=tariff_of(world).zero())


def departed(leg: WorkingLeg, incident: Incident) -> bool:
    """A leg whose planned departure is not after the decision time can no longer change."""
    return leg.planned_dep <= incident.decision_time


def apply_actions(world: World, incident: Incident, plan: RecoveryPlan) -> WorkingState:
    state = fork(world)
    vehicles = {v.id: v for v in world.vehicles}
    drivers = {d.id: d for d in world.drivers}
    tariff = tariff_of(world)

    for i, action in enumerate(plan.actions):
        if isinstance(action, NoAction):
            continue
        if isinstance(action, ReassignLegs):
            unknown = [x for x in action.leg_ids if x not in state.legs]
            if action.vehicle_id not in vehicles:
                unknown.append(action.vehicle_id)
            if action.driver_id not in drivers:
                unknown.append(action.driver_id)
            if unknown:
                state.violate(
                    ViolationCode.UNKNOWN_ENTITY,
                    f"Unknown id(s) {', '.join(unknown)}.",
                    tuple(unknown),
                    i,
                )
                continue
            if action.vehicle_id == broken_vehicle_id(incident):
                state.violate(
                    ViolationCode.VEHICLE_UNAVAILABLE,
                    f"{action.vehicle_id} is the broken vehicle.",
                    (action.vehicle_id,),
                    i,
                )
            # An absent driver may take a leg after a known return (the scheduler makes it wait);
            # one who is gone for the rest of the horizon may not take any.
            if (
                action.driver_id == absent_driver_id(incident)
                and incident.available_again_at is None
            ):
                state.violate(
                    ViolationCode.DRIVER_UNAVAILABLE,
                    f"{action.driver_id} is unavailable for the rest of the horizon.",
                    (action.driver_id,),
                    i,
                )
            elif not drivers[action.driver_id].available:
                state.violate(
                    ViolationCode.DRIVER_UNAVAILABLE,
                    f"Driver {action.driver_id} is not available.",
                    (action.driver_id,),
                    i,
                )
            for leg_id in action.leg_ids:
                leg = state.legs[leg_id]
                if departed(leg, incident):
                    state.violate(
                        ViolationCode.ALREADY_DEPARTED,
                        f"{leg_id} departed before the decision time.",
                        (leg_id,),
                        i,
                    )
                leg.vehicle_id, leg.driver_id, leg.reassigned_by = (
                    action.vehicle_id,
                    action.driver_id,
                    i,
                )
            state.action_cost += tariff.reassign()
            state.applied.append(
                AppliedAction(
                    i,
                    action.type,
                    action.leg_ids[0],
                    {"vehicle_id": action.vehicle_id, "driver_id": action.driver_id},
                )
            )
        elif isinstance(action, TransferShipment):
            sid, src, dst = action.shipment_id, action.from_leg, action.to_leg
            unknown = [x for x in (sid,) if x not in state.routes]
            unknown += [x for x in (src, dst) if x not in state.legs]
            if unknown:
                state.violate(
                    ViolationCode.UNKNOWN_ENTITY,
                    f"Unknown id(s) {', '.join(unknown)}.",
                    tuple(unknown),
                    i,
                )
                continue
            route = state.routes[sid]
            if src not in route or dst in route:
                state.violate(
                    ViolationCode.ROUTE_DISCONTINUITY,
                    f"{sid} is not on {src}, or is already on {dst}.",
                    (sid, src, dst),
                    i,
                )
                continue
            for leg_id in (src, dst):
                if departed(state.legs[leg_id], incident):
                    state.violate(
                        ViolationCode.ALREADY_DEPARTED,
                        f"{leg_id} departed before the decision time.",
                        (leg_id,),
                        i,
                    )
            route[route.index(src)] = dst
            state.legs[src].shipment_ids.remove(sid)
            state.legs[dst].shipment_ids.append(sid)
            state.legs[dst].cargo_added_by = i
            state.action_cost += tariff.transfer()
            state.applied.append(
                AppliedAction(i, action.type, sid, {"from_leg": src, "to_leg": dst})
            )
        elif isinstance(action, HoldDeparture):
            if action.leg_id not in state.legs:
                state.violate(
                    ViolationCode.UNKNOWN_ENTITY,
                    f"Unknown leg {action.leg_id}.",
                    (action.leg_id,),
                    i,
                )
                continue
            leg = state.legs[action.leg_id]
            total = leg.hold_min + action.minutes
            if total > world.rules.max_hold_min:
                state.violate(
                    ViolationCode.HOLD_OUT_OF_BOUNDS,
                    f"Hold on {leg.id} totals {total} min > {world.rules.max_hold_min}.",
                    (leg.id,),
                    i,
                )
                continue
            if departed(leg, incident):
                state.violate(
                    ViolationCode.ALREADY_DEPARTED,
                    f"{leg.id} departed before the decision time.",
                    (leg.id,),
                    i,
                )
            leg.hold_min, leg.hold_action = total, i
            state.action_cost += tariff.hold()
            state.applied.append(AppliedAction(i, action.type, leg.id, {"minutes": action.minutes}))
    return state
