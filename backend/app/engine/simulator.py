"""Deterministic temporal simulator — the production EnginePort implementation.

Status: NOT IMPLEMENTED — owner: Wassim, ticket SYS-03 (with SYS-02, SYS-04).

Algorithm (playbook p.13):
    evaluate(world, incident, plan):
        fork = copy(world); apply_incident(fork)
        apply_typed_actions(fork, plan); validate_static(fork)
        graph = build_resource_precedence(fork)
        reject_cycles(graph); schedule_legs(graph, fork)
        validate_dynamic_resource_intervals(fork)
        outcomes = check_transfers_and_deadlines(fork)
        events, causes = build_evidence(fork, outcomes)
        return SimulationResult(origin=ENGINE, ...)

Rules: integer minutes; loading start >= max(planned_dep - load_min, vehicle available,
previous vehicle end + turnaround, previous driver end + gap, reposition arrival);
transfer cargo must be ready (inbound unload end + transfer_processing_min) by the
outbound LOADING START, not the departure; a missed connection leaves the shipment
UNFULFILLED (no automatic rebooking in P0); ties sorted by stable ids.
Must pass the independent golden oracle (docs/golden, Aya 2) before being trusted.
"""

from __future__ import annotations

from app.domain.actions import RecoveryPlan
from app.domain.incident import Incident
from app.domain.results import LegOption, SimulationResult, VehicleOption
from app.domain.world import World


class DeterministicEngine:
    """EnginePort implementation. Every method raises until SYS-03 lands."""

    def impact(self, world: World, incident: Incident) -> SimulationResult:
        raise NotImplementedError("SYS-03: DeterministicEngine.impact")

    def evaluate(self, world: World, incident: Incident, plan: RecoveryPlan) -> SimulationResult:
        raise NotImplementedError("SYS-03: DeterministicEngine.evaluate")

    def options_for_leg(self, world: World, leg_id: str) -> list[VehicleOption]:
        raise NotImplementedError("SYS-03: DeterministicEngine.options_for_leg")

    def alternatives(self, world: World, shipment_id: str) -> list[LegOption]:
        raise NotImplementedError("SYS-03: DeterministicEngine.alternatives")
