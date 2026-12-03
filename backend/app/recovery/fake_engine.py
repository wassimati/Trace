"""FakeEngine — a clearly labelled stand-in for EnginePort.

Status: CONTRACT DEVELOPMENT ONLY. Owner: Soultane (may extend for agent tests).

Purpose: let the recovery/agent layer and API wiring be built before the deterministic
simulator exists. It does NOT simulate anything. Its numbers are arbitrary but stable,
and every result has origin=FAKE_ENGINE so it can never be mistaken for engine output.

Rules:
* Never register FakeEngine as the production engine (see app.config / app.main).
* Never put FakeEngine numbers in the README, video, benchmark or golden files.
"""

from __future__ import annotations

import hashlib
import json

from app.domain.actions import (
    HoldDeparture,
    NoAction,
    PlanSource,
    ReassignLegs,
    RecoveryPlan,
    TransferShipment,
)
from app.domain.incident import Incident
from app.domain.results import (
    LegOption,
    ResultOrigin,
    ScenarioMetrics,
    SimulationResult,
    VehicleOption,
)
from app.domain.world import VehicleType, World
from app.recovery.ports import UnknownEntityError

FAKE_BASELINE_PENALTY_EUR = 1000.0
"""Arbitrary constant. Not derived from the playbook or the cost model."""


def _hash(*parts: object) -> str:
    blob = json.dumps(parts, sort_keys=True, default=str).encode()
    return hashlib.sha256(blob).hexdigest()[:16]


class FakeEngine:
    """Implements EnginePort with deterministic placeholder values."""

    def impact(self, world: World, incident: Incident) -> SimulationResult:
        plan = RecoveryPlan(id="P-NOACTION", source=PlanSource.NO_ACTION, actions=(NoAction(),))
        return self.evaluate(world, incident, plan)

    def evaluate(self, world: World, incident: Incident, plan: RecoveryPlan) -> SimulationResult:
        if incident.target_vehicle_id not in {v.id for v in world.vehicles}:
            raise UnknownEntityError("vehicle", incident.target_vehicle_id)
        cm = world.cost_model
        action_cost = 0.0
        for a in plan.actions:
            if isinstance(a, ReassignLegs):
                action_cost += cm.reassign_eur
            elif isinstance(a, TransferShipment):
                action_cost += cm.transfer_eur
            elif isinstance(a, HoldDeparture):
                action_cost += cm.hold_eur
        # Fake rule: each non-trivial action halves the placeholder penalty.
        n_effective = sum(1 for a in plan.actions if a.type != "NO_ACTION")
        penalty = FAKE_BASELINE_PENALTY_EUR / (2**n_effective)
        state_hash = _hash(
            world.world_id, world.version, incident.model_dump(), plan.model_dump(), "fake"
        )
        return SimulationResult(
            scenario_id=f"fake-{plan.id}",
            plan_id=plan.id,
            source=plan.source,
            origin=ResultOrigin.FAKE_ENGINE,
            world_id=world.world_id,
            world_version=world.version,
            feasible=True,
            metrics=ScenarioMetrics(
                objective_eur=action_cost + penalty,
                action_cost_eur=action_cost,
                penalty_eur=penalty,
            ),
            state_hash=state_hash,
        )

    def options_for_leg(self, world: World, leg_id: str) -> list[VehicleOption]:
        if leg_id not in {lg.id for lg in world.legs}:
            raise UnknownEntityError("leg", leg_id)
        leg = world.leg(leg_id)
        needs_reefer = any(world.shipment(s).requires_reefer for s in leg.shipment_ids)
        out = []
        for v in sorted(world.vehicles, key=lambda v: v.id):
            if v.id == leg.vehicle_id:
                continue
            ok = v.type == VehicleType.REEFER or not needs_reefer
            out.append(
                VehicleOption(
                    vehicle_id=v.id,
                    vehicle_type=v.type,
                    location=v.location,
                    capacity_pallets=v.capacity_pallets,
                    spare_pallets=v.capacity_pallets,
                    available_from=v.available_from,
                    eligible=ok,
                    reasons=() if ok else ("FAKE: reefer required",),
                )
            )
        return sorted(out, key=lambda o: (not o.eligible, o.vehicle_id))

    def alternatives(self, world: World, shipment_id: str) -> list[LegOption]:
        if shipment_id not in {s.id for s in world.shipments}:
            raise UnknownEntityError("shipment", shipment_id)
        ship = world.shipment(shipment_id)
        out = []
        for lg in world.legs:
            if lg.id in ship.leg_ids:
                continue
            v = world.vehicle(lg.vehicle_id)
            out.append(
                LegOption(
                    leg_id=lg.id,
                    vehicle_id=v.id,
                    origin=lg.origin,
                    destination=lg.destination,
                    planned_dep=lg.planned_dep,
                    loading_cutoff=lg.planned_load_start,
                    spare_pallets=v.capacity_pallets,
                    reefer=v.type == VehicleType.REEFER,
                    eligible=True,
                    reasons=("FAKE: not checked",),
                )
            )
        return sorted(out, key=lambda o: (o.loading_cutoff, o.leg_id))
