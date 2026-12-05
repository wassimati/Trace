"""ScenarioDetail (plan, result, graph overlay) for one evaluated plan.

Shared by the v1 run service (`app.api.service`) and the v2 recover analysis (ENG-05), so both
build the overlay the same way.
"""

from __future__ import annotations

from app.domain.actions import PlanSource, RecoveryPlan
from app.domain.incident import Incident
from app.domain.results import ScenarioDetail, ScenarioSummary, SimulationResult, WorldGraph
from app.engine.causal import scenario_overlay
from app.engine.graph import build_dependency_graph, dependency_edges
from app.engine.interventions import apply_actions


def scenario_detail(
    world,
    graph: WorldGraph,
    incident: Incident,
    plan: RecoveryPlan,
    result: SimulationResult,
    summary: ScenarioSummary,
    baseline: SimulationResult | None,
) -> ScenarioDetail:
    """`world` is a v1 World or an ENG-01 SnapshotWorld; `graph` is `world_graph(world)`.
    The no-action scenario is drawn without a baseline (it is the baseline)."""
    state = apply_actions(world, incident, plan)
    edges = tuple(dependency_edges(build_dependency_graph(world, state)))
    overlay = scenario_overlay(
        graph,
        result,
        baseline if plan.source != PlanSource.NO_ACTION else None,
        incident.target_vehicle_id,
        edges,
    )
    return ScenarioDetail(
        summary=summary,
        plan=plan,
        result=result,
        node_overlay=overlay.node_overlay,
        edge_overlay=overlay.edge_overlay,
        added_nodes=overlay.added_nodes,
        added_edges=overlay.added_edges,
    )
