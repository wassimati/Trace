"""Bounded deterministic beam search. Ticket DEC-01. Not exhaustive."""

from __future__ import annotations

from app.domain.actions import HoldDeparture, PlanSource, ReassignLegs, TransferShipment
from app.domain.incident import Incident, absent_driver_id, broken_vehicle_id
from app.domain.world import World
from app.recovery.greedy import affected_legs, replacement_drivers
from app.recovery.ports import EnginePort
from app.recovery.scoring import Evaluated, make_plan, rank, signature

HOLD_STEPS = (10, 15, 30, 45, 60)
MAX_ACTIONS = 4  # RecoveryPlan limit


def candidate_actions(engine: EnginePort, world: World, incident: Incident) -> list:
    legs = affected_legs(world, incident)
    shipments = sorted({s for lg in legs for s in lg.shipment_ids})
    actions: list = []
    for sid in shipments:
        route = [world.leg(i) for i in world.shipment(sid).leg_ids]
        for alt in engine.alternatives(world, sid):
            for source in route:
                if (source.origin, source.destination) == (alt.origin, alt.destination):
                    actions.append(
                        TransferShipment(shipment_id=sid, from_leg=source.id, to_leg=alt.leg_id)
                    )
    absent = absent_driver_id(incident)
    for lg in legs:
        if absent is not None and lg.driver_id == absent:
            actions += _driver_swaps(world, incident, lg)
            continue
        if lg.planned_dep <= incident.decision_time:
            continue  # under way (a delayed leg): only transfers and holds downstream can help
        # ineligible options are kept: a transfer may remove the reason; evaluate() decides
        for option in engine.options_for_leg(world, lg.id):
            if option.vehicle_id not in (lg.vehicle_id, broken_vehicle_id(incident)):
                actions.append(
                    ReassignLegs(
                        leg_ids=(lg.id,), vehicle_id=option.vehicle_id, driver_id=lg.driver_id
                    )
                )
    onward = sorted({i for s in shipments for i in world.shipment(s).leg_ids[1:]})
    limit = world.rules.max_hold_min
    actions += [
        HoldDeparture(leg_id=i, minutes=m) for i in onward for m in HOLD_STEPS if m <= limit
    ]
    return actions


def _driver_swaps(world: World, incident: Incident, leg) -> list:
    """Driver incidents (ENG-04): give `leg` to another driver on the same vehicle; if the absent
    driver comes back, also let them take over that driver's next leg (a swap in two steps)."""
    out: list = []
    for d in replacement_drivers(world, incident, leg):
        out.append(ReassignLegs(leg_ids=(leg.id,), vehicle_id=leg.vehicle_id, driver_id=d.id))
        if incident.available_again_at is None:
            continue
        theirs = sorted(
            (x for x in world.legs if x.driver_id == d.id and x.planned_dep > leg.planned_dep),
            key=lambda x: (x.planned_dep, x.id),
        )[:1]
        out += [
            ReassignLegs(leg_ids=(x.id,), vehicle_id=x.vehicle_id, driver_id=leg.driver_id)
            for x in theirs
        ]
    return out


def _beam(children: list[Evaluated], width: int) -> list[Evaluated]:
    """Keep the best plan of each mix of action types, then fill by rank. A pure cost beam
    drops enabling steps (a transfer costs money and pays off only after a later hold)."""
    ranked = rank(children)
    keep: dict[str, Evaluated] = {}
    mixes: set[tuple[str, ...]] = set()
    for item in ranked:
        mix = tuple(sorted(a.type for a in item.plan.actions))
        if mix not in mixes:
            mixes.add(mix)
            keep[item.plan.id] = item
    for item in ranked:
        if len(keep) >= width:
            break
        keep[item.plan.id] = item
    return list(keep.values())[:width]


def search_plans(
    engine: EnginePort,
    world: World,
    incident: Incident,
    max_simulations: int = 100,
    *,
    beam_width: int = 6,
    depth: int = 4,
    stats: dict[str, int] | None = None,
    seeds: list[tuple] | None = None,
) -> tuple[list[Evaluated], int]:
    """(ranked feasible SEARCH plans, evaluate() calls used)."""
    pool = candidate_actions(engine, world, incident)
    found: list[Evaluated] = []
    # seeds warm-start the beam: their actions are extended instead of the empty plan
    frontier: list[tuple] = [tuple(s) for s in seeds] if seeds else [()]
    seen: set[str] = set()
    used = expanded = pruned = 0
    for _ in range(depth):
        children: list[Evaluated] = []
        for parent in frontier:
            if len(parent) >= MAX_ACTIONS:
                continue
            if used < max_simulations:
                expanded += 1
            for action in pool:
                if used >= max_simulations:
                    break
                actions = (*parent, action)
                key = signature(actions)
                if action in parent or key in seen:
                    continue
                seen.add(key)
                used += 1
                result = engine.evaluate(world, incident, make_plan(PlanSource.SEARCH, actions))
                if result.feasible:
                    plan = make_plan(PlanSource.SEARCH, actions, "Bounded deterministic search")
                    children.append(Evaluated(plan, result))
        if not children:
            break
        found += children
        kept = _beam(children, beam_width)
        pruned += len(children) - len(kept)
        frontier = [c.plan.actions for c in kept]
    if stats is not None:
        stats.update(nodes_expanded=expanded, pruned=pruned)
    return rank(found), used
