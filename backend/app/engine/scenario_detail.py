"""ScenarioDetail (plan, result, graph overlay) for one evaluated plan.

Shared by the v1 run service (`app.api.service`) and the v2 recover analysis (ENG-05), so both
build the overlay the same way.
"""

from __future__ import annotations

from app.domain.actions import PlanSource, RecoveryPlan
from app.domain.incident import (
    DriverUnavailableIncident,
    Incident,
    LegDelayIncident,
    VehicleBreakdownIncident,
    subject_id,
)
from app.domain.results import (
    GraphEdge,
    GraphEdgeKind,
    GraphNode,
    GraphNodeKind,
    ScenarioDetail,
    ScenarioSummary,
    SimulationResult,
    WorldGraph,
)
from app.engine.causal import scenario_overlay
from app.engine.graph import build_dependency_graph, dependency_edges
from app.engine.interventions import apply_actions


def incident_root(world, incident: Incident) -> tuple[GraphNode | None, tuple[GraphEdge, ...]]:
    """Where the chain reaction starts in the graph. A vehicle or a leg is already a node of the
    world graph. A driver or a site is not: it becomes an INCIDENT node, linked to the legs it
    touches by ASSIGNMENT edges (incident -> leg context), so the graph contract is unchanged."""
    if isinstance(incident, VehicleBreakdownIncident | LegDelayIncident):
        return None, ()
    root = subject_id(incident)
    if isinstance(incident, DriverUnavailableIncident):
        label, legs = f"{root} unavailable", [lg for lg in world.legs if lg.driver_id == root]
    else:
        label = f"{root} closed"
        legs = [lg for lg in world.legs if root in (lg.origin, lg.destination)]
    node = GraphNode(id=root, kind=GraphNodeKind.INCIDENT, label=label[:80])
    edges = tuple(
        GraphEdge(id=f"e-{root}-{lg.id}", source=root, target=lg.id, kind=GraphEdgeKind.ASSIGNMENT)
        for lg in sorted(legs, key=lambda x: x.id)
    )
    return node, edges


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
        subject_id(incident),
        edges,
    )
    root, root_edges = incident_root(world, incident)
    return ScenarioDetail(
        summary=summary,
        plan=plan,
        result=result,
        node_overlay=overlay.node_overlay,
        edge_overlay=overlay.edge_overlay,
        added_nodes=((root,) if root else ()) + tuple(overlay.added_nodes),
        added_edges=root_edges + tuple(overlay.added_edges),
    )
