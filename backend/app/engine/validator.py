"""Static feasibility checks on a scenario's working state. Ticket SYS-02.

Returns ConstraintViolation records (never raises) for refrigeration eligibility, pallet
capacity, route continuity and driver availability. Timing checks (shifts, availability
windows, locations) need the schedule and live in app.engine.simulator.
"""

from __future__ import annotations

import itertools

from app.domain.results import ConstraintViolation, ViolationCode
from app.domain.world import World
from app.engine.interventions import WorkingState, fork


def _blame(leg, *, cargo: bool) -> int | None:
    """Action that made this leg's resource/cargo combination: reassignment first."""
    if leg.reassigned_by is not None:
        return leg.reassigned_by
    return leg.cargo_added_by if cargo else None


def validate_static(world: World, state: WorkingState) -> list[ConstraintViolation]:
    vehicles = {v.id: v for v in world.vehicles}
    drivers = {d.id: d for d in world.drivers}
    shipments = {s.id: s for s in world.shipments}
    out: list[ConstraintViolation] = []

    for leg in sorted(state.legs.values(), key=lambda x: x.id):
        vehicle = vehicles[leg.vehicle_id]
        cargo = [shipments[s] for s in sorted(leg.shipment_ids)]
        cold = [s.id for s in cargo if s.requires_reefer]
        if cold and vehicle.type != "REEFER":
            out.append(
                ConstraintViolation(
                    code=ViolationCode.REEFER_REQUIRED,
                    message=f"{', '.join(cold)} need a reefer; {vehicle.id} is {vehicle.type}.",
                    entity_ids=(leg.id, vehicle.id, *cold),
                    action_index=_blame(leg, cargo=True),
                )
            )
        pallets = sum(s.pallets for s in cargo)
        if pallets > vehicle.capacity_pallets:
            out.append(
                ConstraintViolation(
                    code=ViolationCode.CAPACITY_EXCEEDED,
                    message=f"{leg.id} carries {pallets} pallets; {vehicle.id} holds "
                    f"{vehicle.capacity_pallets}.",
                    entity_ids=(leg.id, vehicle.id),
                    action_index=_blame(leg, cargo=True),
                )
            )
        if not drivers[leg.driver_id].available:
            out.append(
                ConstraintViolation(
                    code=ViolationCode.DRIVER_UNAVAILABLE,
                    message=f"Driver {leg.driver_id} is not available.",
                    entity_ids=(leg.id, leg.driver_id),
                    action_index=leg.reassigned_by,
                )
            )

    base_routes = {s.id: s.leg_ids for s in world.shipments}
    for sid in sorted(state.routes):
        route = [state.legs[i] for i in state.routes[sid]]
        base = [state.legs[i] for i in base_routes[sid]]
        broken = any(a.destination != b.origin for a, b in itertools.pairwise(route))
        if broken or (route[0].origin, route[-1].destination) != (
            base[0].origin,
            base[-1].destination,
        ):
            out.append(
                ConstraintViolation(
                    code=ViolationCode.ROUTE_DISCONTINUITY,
                    message=f"{sid} route {' -> '.join(state.routes[sid])} does not connect "
                    f"{base[0].origin} to {base[-1].destination}.",
                    entity_ids=(sid,),
                    action_index=max(
                        (lg.cargo_added_by for lg in route if lg.cargo_added_by is not None),
                        default=None,
                    ),
                )
            )
    return out


def validate_world(world: World) -> list[ConstraintViolation]:
    """Checks the planned (unmodified) world. Referential integrity is enforced by `World`."""
    return validate_static(world, fork(world))
