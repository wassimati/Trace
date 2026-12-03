"""Greedy dispatcher baseline. Ticket DEC-01."""

from __future__ import annotations

from app.domain.actions import PlanSource, ReassignLegs
from app.domain.incident import Incident
from app.domain.world import Leg, World
from app.recovery.ports import EnginePort
from app.recovery.scoring import Evaluated, make_plan


def affected_legs(world: World, incident: Incident) -> list[Leg]:
    """Legs of the broken vehicle that have not departed at decision time."""
    legs = [
        lg
        for lg in world.legs
        if lg.vehicle_id == incident.target_vehicle_id and lg.planned_dep > incident.decision_time
    ]
    return sorted(legs, key=lambda lg: (lg.planned_dep, lg.id))


def greedy_plan(engine: EnginePort, world: World, incident: Incident) -> Evaluated | None:
    """First feasible eligible replacement for the earliest affected leg, nearest first."""
    legs = affected_legs(world, incident)
    if not legs:
        return None
    leg = legs[0]
    options = [
        o
        for o in engine.options_for_leg(world, leg.id)
        if o.eligible and o.vehicle_id != incident.target_vehicle_id
    ]
    for option in sorted(options, key=lambda o: (o.reposition_min, o.vehicle_id)):
        # FX-10: the reassigned leg keeps its driver
        action = ReassignLegs(
            leg_ids=(leg.id,), vehicle_id=option.vehicle_id, driver_id=leg.driver_id
        )
        plan = make_plan(PlanSource.GREEDY, [action], "First feasible replacement vehicle")
        result = engine.evaluate(world, incident, plan)
        if result.feasible:
            return Evaluated(plan, result)
    return None
