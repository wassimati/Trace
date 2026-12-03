"""EnginePort — the frozen contract between the recovery/agent layer and the engine.

Status: FROZEN v1 for parallel development (SYS-01 / AI-04). Changing a signature or a
model requires an announcement to all four members, a docs/decisions.md entry and
`make contracts`.

Implementations
---------------
* app.engine.simulator.DeterministicEngine — production (Wassim, SYS-03). Not yet built.
* app.recovery.fake_engine.FakeEngine     — contract development / tests only (Soultane).
  Every result it returns carries origin=FAKE_ENGINE and must never reach the demo.

Semantics
---------
* Synchronous. The engine is CPU-bound, deterministic and fast; async callers (the
  orchestrator) should use `await asyncio.to_thread(engine.evaluate, ...)`.
* Snapshot isolation. `world` is an immutable snapshot; implementations fork it internally.
  Calling any method never changes `world` or any later result.
* Determinism. Identical (world, incident, plan) -> identical SimulationResult, including
  `state_hash` and evidence ids. No wall-clock, randomness or unordered iteration.
* Validation guarantee. `evaluate` never raises for an infeasible plan: hard violations
  (wrong vehicle type, capacity, departed leg, location, driver overlap/shift, hold out of
  bounds, unknown ids inside the plan ...) are returned as `violations` with
  `feasible=False`. Service lateness is NOT a violation — it is a soft penalty in metrics.
* Responsibility split. The engine computes outcomes and the explicit objective
  (`metrics.objective_eur`, from world.cost_model). It does NOT rank plans. Ranking,
  tie-breaking and the recommendation belong to app.recovery.scoring (Soultane).

Errors (raised, not returned)
-----------------------------
* UnknownEntityError — an id passed as a direct argument (incident.target_vehicle_id,
  leg_id, shipment_id) does not exist in the world.
* EngineInputError   — the incident itself is unusable (e.g. decision_time outside the day).

Example
-------
    world = World.model_validate_json(Path(".../demo_mini.json").read_text())
    incident = VehicleBreakdownIncident(target_vehicle_id="T-07", at=500,
                                        repair_min=90, decision_time=500)
    baseline = engine.impact(world, incident)              # NO_ACTION future
    result = engine.evaluate(world, incident, plan)        # one candidate future
    options = engine.options_for_leg(world, "L-12")        # who could run L-12?
    alts = engine.alternatives(world, "SH-21")             # where else could SH-21 go?

P1 (not part of v1): stress(world, incident, plan, perturbation) -> SimulationResult.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from app.domain.actions import RecoveryPlan
from app.domain.incident import Incident
from app.domain.results import LegOption, SimulationResult, VehicleOption
from app.domain.world import World


class EngineError(Exception):
    """Base class for errors raised by EnginePort implementations."""


class UnknownEntityError(EngineError):
    def __init__(self, kind: str, entity_id: str) -> None:
        super().__init__(f"unknown {kind}: {entity_id}")
        self.kind = kind
        self.entity_id = entity_id


class EngineInputError(EngineError):
    """The incident or request is structurally unusable."""


@runtime_checkable
class EnginePort(Protocol):
    def impact(self, world: World, incident: Incident) -> SimulationResult:
        """Simulate the incident with NO_ACTION. Result source=NO_ACTION."""
        ...

    def evaluate(self, world: World, incident: Incident, plan: RecoveryPlan) -> SimulationResult:
        """Apply plan on an isolated fork and simulate. Never raises for infeasibility."""
        ...

    def options_for_leg(self, world: World, leg_id: str) -> list[VehicleOption]:
        """Vehicles that could run `leg_id`, eligible ones first, stable order by id."""
        ...

    def alternatives(self, world: World, shipment_id: str) -> list[LegOption]:
        """Other legs that could carry `shipment_id`, stable order by loading_cutoff, id."""
        ...
