"""Simulation result, scenario, recommendation, option and graph payload contracts.

Status: INITIAL CONTRACT (SYS-01/SYS-04) — ready for team review.

`origin` on every result says where the numbers came from:
  ENGINE       - the production deterministic simulator (the only source for demo figures)
  FAKE_ENGINE  - app.recovery.fake_engine.FakeEngine (contract development / tests only)
  FIXTURE      - a hand-written contract example or UI mock (illustrative, not measured)
The UI must label anything that is not ENGINE.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Self

from pydantic import Field, model_validator

from app.domain.actions import PlanSource, RecoveryPlan
from app.domain.events import SimulationEvent
from app.domain.world import (
    DependencyConstraint,
    DurationMin,
    EntityId,
    Frozen,
    Minute,
    Priority,
    VehicleType,
)

NonNegInt = Annotated[int, Field(ge=0, strict=True)]


class ResultOrigin(StrEnum):
    ENGINE = "ENGINE"
    FAKE_ENGINE = "FAKE_ENGINE"
    FIXTURE = "FIXTURE"


class ViolationCode(StrEnum):
    """Hard constraint violations. Any violation makes a plan infeasible (not ranked)."""

    UNKNOWN_ENTITY = "UNKNOWN_ENTITY"
    ALREADY_DEPARTED = "ALREADY_DEPARTED"
    VEHICLE_UNAVAILABLE = "VEHICLE_UNAVAILABLE"
    VEHICLE_OVERLAP = "VEHICLE_OVERLAP"
    REEFER_REQUIRED = "REEFER_REQUIRED"
    CAPACITY_EXCEEDED = "CAPACITY_EXCEEDED"
    DRIVER_UNAVAILABLE = "DRIVER_UNAVAILABLE"
    DRIVER_OVERLAP = "DRIVER_OVERLAP"
    DRIVER_SHIFT_EXCEEDED = "DRIVER_SHIFT_EXCEEDED"
    LOCATION_MISMATCH = "LOCATION_MISMATCH"
    ROUTE_DISCONTINUITY = "ROUTE_DISCONTINUITY"
    HOLD_OUT_OF_BOUNDS = "HOLD_OUT_OF_BOUNDS"
    CYCLE_DETECTED = "CYCLE_DETECTED"


class ConstraintViolation(Frozen):
    code: ViolationCode
    message: str = Field(max_length=300)
    entity_ids: tuple[EntityId, ...] = ()
    action_index: NonNegInt | None = None
    """Index of the offending action in the plan, when attributable."""


class LegStatus(StrEnum):
    ON_TIME = "ON_TIME"
    DELAYED = "DELAYED"
    CANCELLED = "CANCELLED"


class LegTiming(Frozen):
    leg_id: EntityId
    vehicle_id: EntityId
    driver_id: EntityId
    planned_load_start: Minute
    planned_dep: Minute
    planned_unload_end: Minute
    load_start: Minute | None
    dep: Minute | None
    arrival: Minute | None
    unload_end: Minute | None
    delay_min: NonNegInt = 0
    status: LegStatus
    binding_constraint: str | None = None
    """What set the actual start, e.g. "INCIDENT_REPAIR", "VEHICLE_SEQUENCE", "HOLD"."""
    cause_event_id: EntityId | None = None
    slack_consumed_min: NonNegInt = 0


class ShipmentStatus(StrEnum):
    DELIVERED_ON_TIME = "DELIVERED_ON_TIME"
    DELIVERED_LATE = "DELIVERED_LATE"
    UNFULFILLED = "UNFULFILLED"


class ShipmentOutcome(Frozen):
    shipment_id: EntityId
    priority: Priority
    status: ShipmentStatus
    deadline: Minute
    delivered_at: Minute | None
    late_min: NonNegInt = 0
    penalty_eur: Annotated[float, Field(ge=0)] = 0.0
    missed_connection_leg_id: EntityId | None = None
    cause_event_id: EntityId | None = None


class CausalPath(Frozen):
    """Ordered chain of evidence from the root incident to an outcome."""

    target_entity_id: EntityId
    event_ids: tuple[EntityId, ...] = Field(min_length=1)
    summary: str = Field(max_length=300)


class ScenarioMetrics(Frozen):
    objective_eur: Annotated[float, Field(ge=0)]
    action_cost_eur: Annotated[float, Field(ge=0)] = 0.0
    penalty_eur: Annotated[float, Field(ge=0)] = 0.0
    on_time: NonNegInt = 0
    late: NonNegInt = 0
    unfulfilled: NonNegInt = 0
    critical_breaches: NonNegInt = 0
    hard_violations: NonNegInt = 0


class SimulationResult(Frozen):
    """Everything the engine computed for one (world, incident, plan) triple."""

    scenario_id: EntityId
    plan_id: EntityId
    source: PlanSource
    origin: ResultOrigin
    world_id: EntityId
    world_version: Annotated[int, Field(ge=1, strict=True)]
    feasible: bool
    violations: tuple[ConstraintViolation, ...] = ()
    leg_timings: tuple[LegTiming, ...] = ()
    shipment_outcomes: tuple[ShipmentOutcome, ...] = ()
    events: tuple[SimulationEvent, ...] = ()
    causal_paths: tuple[CausalPath, ...] = ()
    metrics: ScenarioMetrics
    evidence_ids: tuple[EntityId, ...] = ()
    state_hash: str = Field(min_length=8, max_length=128)
    """Hash of the canonical inputs+outputs. Same inputs -> same hash."""


class ScenarioSummary(Frozen):
    """Compact row for the Scenario Lab."""

    scenario_id: EntityId
    plan_id: EntityId
    label: str = Field(max_length=120)
    source: PlanSource
    origin: ResultOrigin
    feasible: bool
    metrics: ScenarioMetrics
    rank: Annotated[int, Field(ge=1, strict=True)] | None = None
    """1 = best evaluated feasible plan. None for infeasible plans."""
    rejection_reason: str | None = Field(default=None, max_length=300)


class NodeStatus(StrEnum):
    NORMAL = "NORMAL"
    ROOT = "ROOT"
    AT_RISK = "AT_RISK"
    DELAYED = "DELAYED"
    MISSED = "MISSED"
    CANCELLED = "CANCELLED"
    RECOVERED = "RECOVERED"


class NodeOverlay(Frozen):
    node_id: EntityId
    status: NodeStatus
    delay_min: NonNegInt = 0
    evidence_ids: tuple[EntityId, ...] = ()


class EdgeOverlay(Frozen):
    edge_id: EntityId
    active_delay_min: NonNegInt = 0
    binding: bool = False


class Recommendation(Frozen):
    """The best evaluated feasible plan — never claimed to be a global optimum."""

    scenario_id: EntityId | None
    """None when no feasible plan was found (an honest outcome)."""
    plan_id: EntityId | None
    goal_achieved: bool
    """False when even the best feasible plan leaves critical breaches."""
    headline: str = Field(max_length=200)
    evidence_ids: tuple[EntityId, ...] = ()
    assumptions: tuple[str, ...] = ()
    compared_scenarios: NonNegInt = 0


# --------------------------------------------------------------------------- EnginePort options


class VehicleOption(Frozen):
    """Candidate vehicle for a leg, as computed by the engine (read-only tool output)."""

    vehicle_id: EntityId
    vehicle_type: VehicleType
    location: EntityId
    capacity_pallets: NonNegInt
    spare_pallets: NonNegInt
    available_from: Minute
    reposition_min: DurationMin = 0
    reposition_km: Annotated[float, Field(ge=0)] = 0.0
    eligible: bool
    reasons: tuple[str, ...] = ()
    """Why the option is ineligible or what it would displace."""


class LegOption(Frozen):
    """Alternative leg a shipment could move to (read-only tool output)."""

    leg_id: EntityId
    vehicle_id: EntityId
    origin: EntityId
    destination: EntityId
    planned_dep: Minute
    loading_cutoff: Minute
    """Cargo must be ready by this time (= departure - load_min)."""
    spare_pallets: NonNegInt
    reefer: bool
    eligible: bool
    reasons: tuple[str, ...] = ()


# --------------------------------------------------------------------------- graph payload


class GraphNodeKind(StrEnum):
    INCIDENT = "INCIDENT"
    VEHICLE = "VEHICLE"
    LEG = "LEG"
    SHIPMENT = "SHIPMENT"


class GraphEdgeKind(StrEnum):
    AFFECTS = "AFFECTS"
    """Incident -> vehicle (run-scoped graphs only)."""
    DEPENDENCY = "DEPENDENCY"
    """Leg -> leg causal dependency. Carries typed constraints; can propagate delay."""
    ASSIGNMENT = "ASSIGNMENT"
    """Vehicle/incident -> leg context. Does not itself propagate between legs."""
    CARRIES = "CARRIES"
    """Leg -> shipment context."""


class GraphNode(Frozen):
    id: EntityId
    kind: GraphNodeKind
    label: str = Field(max_length=80)
    planned_start: Minute | None = None
    planned_end: Minute | None = None
    status: NodeStatus = NodeStatus.NORMAL
    evidence_ids: tuple[EntityId, ...] = ()


class GraphEdge(Frozen):
    id: EntityId
    source: EntityId
    target: EntityId
    kind: GraphEdgeKind
    constraints: tuple[DependencyConstraint, ...] = ()
    """Non-empty exactly for DEPENDENCY edges. Never collapsed into a single type."""
    active_delay_min: NonNegInt = 0
    binding: bool = False

    @model_validator(mode="after")
    def _constraints_match_kind(self) -> Self:
        if (self.kind == GraphEdgeKind.DEPENDENCY) != bool(self.constraints):
            raise ValueError("constraints are required for DEPENDENCY edges and only for them")
        return self


class WorldGraph(Frozen):
    world_id: EntityId
    world_version: Annotated[int, Field(ge=1, strict=True)]
    nodes: tuple[GraphNode, ...]
    edges: tuple[GraphEdge, ...]


# --------------------------------------------------------------------------- scenario detail


class ScenarioDetail(Frozen):
    summary: ScenarioSummary
    plan: RecoveryPlan
    result: SimulationResult
    node_overlay: tuple[NodeOverlay, ...] = ()
    edge_overlay: tuple[EdgeOverlay, ...] = ()
    added_nodes: tuple[GraphNode, ...] = ()
    """Nodes that exist only in this scenario (e.g. an inserted DEADHEAD leg)."""
    added_edges: tuple[GraphEdge, ...] = ()
    """Edges that exist only in this scenario (e.g. a new TRANSFER after a transfer action)."""
