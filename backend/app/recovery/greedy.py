"""Greedy dispatcher baseline. Ticket DEC-01."""

from __future__ import annotations

from app.domain.actions import PlanSource, ReassignLegs
from app.domain.incident import (
    Incident,
    LegDelayIncident,
    SiteDisruptionIncident,
    absent_driver_id,
    broken_vehicle_id,
)
from app.domain.world import Driver, Leg, World
from app.recovery.ports import EnginePort
from app.recovery.scoring import Evaluated, make_plan


def affected_legs(world: World, incident: Incident) -> list[Leg]:
    """Legs the incident touches: the broken vehicle's or absent driver's legs not departed at
    decision time; the delayed leg itself (it may be under way); legs that load or unload at a
    disrupted site and have not finished by the incident time (ENG-04)."""
    if isinstance(incident, LegDelayIncident):
        return [world.leg(incident.target_leg_id)]
    if isinstance(incident, SiteDisruptionIncident):
        site = incident.target_site_id
        legs = [
            lg
            for lg in world.legs
            if site in (lg.origin, lg.destination)
            and lg.planned_dep + lg.travel_min + lg.unload_min > incident.at
        ]
        return sorted(legs, key=lambda lg: (lg.planned_dep, lg.id))
    vehicle, driver = broken_vehicle_id(incident), absent_driver_id(incident)
    legs = [
        lg
        for lg in world.legs
        if (lg.vehicle_id == vehicle or lg.driver_id == driver)
        and lg.planned_dep > incident.decision_time
    ]
    return sorted(legs, key=lambda lg: (lg.planned_dep, lg.id))


MAX_DRIVER_OPTIONS = 8
"""Replacement drivers tried per leg (driver incidents). Bounds the candidate pool."""


def replacement_drivers(world: World, incident: Incident, leg: Leg) -> list[Driver]:
    """Other available drivers for `leg`, those starting the day at its origin first.
    Shift, location and sequence are checked by evaluate(), not here (ENG-04)."""
    absent = absent_driver_id(incident)
    drivers = [d for d in world.drivers if d.available and d.id not in (absent, leg.driver_id)]
    drivers.sort(key=lambda d: (d.initial_location != leg.origin, d.id))
    return drivers[:MAX_DRIVER_OPTIONS]


def greedy_plan(engine: EnginePort, world: World, incident: Incident) -> Evaluated | None:
    """First feasible eligible replacement for the earliest affected leg, nearest first."""
    legs = affected_legs(world, incident)
    if not legs:
        return None
    leg = legs[0]
    if absent_driver_id(incident) is not None:  # same vehicle, another driver
        for driver in replacement_drivers(world, incident, leg):
            action = ReassignLegs(leg_ids=(leg.id,), vehicle_id=leg.vehicle_id, driver_id=driver.id)
            plan = make_plan(PlanSource.GREEDY, [action], "First feasible replacement driver")
            result = engine.evaluate(world, incident, plan)
            if result.feasible:
                return Evaluated(plan, result)
        return None
    options = [
        o
        for o in engine.options_for_leg(world, leg.id)
        if o.eligible and o.vehicle_id != broken_vehicle_id(incident)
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
