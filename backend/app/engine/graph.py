"""Leg dependency DiGraph (NetworkX) and the WorldGraph payload. Ticket SYS-02.

Each (source, target) leg pair stores a LIST of DependencyConstraint under the edge attribute
"constraints" (VEHICLE_SEQUENCE, DRIVER_SEQUENCE, TRANSFER). A second constraint on the same
pair is appended, never overwritten. Context relations (vehicle -> leg, leg -> shipment) are
not part of the causal graph; they appear only in the WorldGraph payload.

Resource sequence = the legs of one vehicle (or driver) in planned order: (planned_dep, id).
"""

from __future__ import annotations

import heapq
import itertools
from collections import defaultdict
from collections.abc import Iterable

import networkx as nx

from app.domain.results import GraphEdge, GraphEdgeKind, GraphNode, GraphNodeKind, WorldGraph
from app.domain.world import ConstraintType, DependencyConstraint, Priority, World
from app.engine.interventions import WorkingLeg, WorkingState, fork


def _order(leg: WorkingLeg) -> tuple[int, str]:
    return (leg.planned_dep, leg.id)


def _add(graph: nx.DiGraph, source: str, target: str, constraint: DependencyConstraint) -> None:
    if graph.has_edge(source, target):
        existing = graph.edges[source, target]["constraints"]
        if constraint not in existing:
            existing.append(constraint)
    else:
        graph.add_edge(source, target, constraints=[constraint])


def build_dependency_graph(world: World, state: WorkingState | None = None) -> nx.DiGraph:
    """Causal leg graph of the (possibly modified) world. Nodes are leg ids."""
    state = state or fork(world)
    rules = world.rules
    graph = nx.DiGraph()
    legs = sorted(state.legs.values(), key=_order)
    for leg in legs:
        graph.add_node(leg.id, planned_dep=leg.planned_dep)

    by_vehicle: dict[str, list[WorkingLeg]] = defaultdict(list)
    by_driver: dict[str, list[WorkingLeg]] = defaultdict(list)
    for leg in legs:
        by_vehicle[leg.vehicle_id].append(leg)
        by_driver[leg.driver_id].append(leg)
    for vehicle_id in sorted(by_vehicle):
        seq = by_vehicle[vehicle_id]
        for a, b in itertools.pairwise(seq):
            _add(
                graph,
                a.id,
                b.id,
                DependencyConstraint(
                    type=ConstraintType.VEHICLE_SEQUENCE,
                    gap_min=rules.vehicle_turnaround_min,
                    resource_id=vehicle_id,
                ),
            )
    for driver_id in sorted(by_driver):
        seq = by_driver[driver_id]
        for a, b in itertools.pairwise(seq):
            _add(
                graph,
                a.id,
                b.id,
                DependencyConstraint(
                    type=ConstraintType.DRIVER_SEQUENCE,
                    gap_min=rules.driver_gap_min,
                    resource_id=driver_id,
                ),
            )
    for sid in sorted(state.routes):
        route = state.routes[sid]
        for a, b in itertools.pairwise(route):
            _add(
                graph,
                a,
                b,
                DependencyConstraint(
                    type=ConstraintType.TRANSFER,
                    gap_min=rules.transfer_processing_min,
                    shipment_id=sid,
                ),
            )
    return graph


def find_cycle(graph: nx.DiGraph) -> list[str] | None:
    """Leg ids on one dependency cycle, or None if the graph is acyclic."""
    try:
        return [edge[0] for edge in nx.find_cycle(graph)]
    except nx.NetworkXNoCycle:
        return None


def schedule_order(graph: nx.DiGraph) -> list[str]:
    """Deterministic topological order; ties by (planned_dep, id). Graph must be acyclic."""
    return list(
        nx.lexicographical_topological_sort(graph, key=lambda n: (graph.nodes[n]["planned_dep"], n))
    )


def direct_schedule_order(state: WorkingState) -> list[str] | None:
    """`schedule_order(build_dependency_graph(world, state))` without building the NetworkX
    graph, or None when that graph would have a cycle (the caller then builds it to name the
    cycle). ENG-03 profile: graph construction plus NetworkX's sort were ~13 % of one
    evaluation at 2,500 vehicles.

    Same order by construction: the edges are the same pairs (resource sequences in planned
    order, then shipment routes; a pair counts once, as in the DiGraph), and the sort key
    (planned_dep, id) is unique per node, so the lexicographically smallest topological order
    that `nx.lexicographical_topological_sort` returns is the one this Kahn's sort returns.
    Acyclic graphs (every schedulable plan) also skip `find_cycle`, which finds nothing there."""
    legs = state.legs
    ordered = sorted(legs.values(), key=_order)
    succ: dict[str, set[str]] = {leg.id: set() for leg in ordered}
    indegree = dict.fromkeys(succ, 0)

    def edge(a: str, b: str) -> None:
        if b not in succ[a]:
            succ[a].add(b)
            indegree[b] += 1

    last_vehicle: dict[str, str] = {}
    last_driver: dict[str, str] = {}
    for leg in ordered:
        if (prev := last_vehicle.get(leg.vehicle_id)) is not None:
            edge(prev, leg.id)
        last_vehicle[leg.vehicle_id] = leg.id
        if (prev := last_driver.get(leg.driver_id)) is not None:
            edge(prev, leg.id)
        last_driver[leg.driver_id] = leg.id
    for route in state.routes.values():
        if any(i not in succ for i in route):
            return None  # not a leg of this state: let the graph path handle it
        for a, b in itertools.pairwise(route):
            edge(a, b)

    ready = [(legs[i].planned_dep, i) for i, d in indegree.items() if d == 0]
    heapq.heapify(ready)
    out: list[str] = []
    while ready:
        _, node = heapq.heappop(ready)
        out.append(node)
        for child in succ[node]:
            indegree[child] -= 1
            if indegree[child] == 0:
                heapq.heappush(ready, (legs[child].planned_dep, child))
    return out if len(out) == len(succ) else None


def constraints_of(graph: nx.DiGraph, source: str, target: str) -> list[DependencyConstraint]:
    return (
        list(graph.edges[source, target]["constraints"]) if graph.has_edge(source, target) else []
    )


# --------------------------------------------------------------------------- WorldGraph payload


def _place(world: World, location_id: str) -> str:
    name = next(loc.name for loc in world.locations if loc.id == location_id)
    return name.removesuffix(" Hub")


def leg_node(world: World, leg: WorkingLeg) -> GraphNode:
    label = f"{leg.id} {_place(world, leg.origin)} → {_place(world, leg.destination)}"
    return GraphNode(
        id=leg.id,
        kind=GraphNodeKind.LEG,
        label=label[:80],
        planned_start=leg.planned_load_start,
        planned_end=leg.planned_unload_end,
    )


def dependency_edges(graph: nx.DiGraph, pairs: Iterable[tuple[str, str]] | None = None):
    for source, target in sorted(pairs if pairs is not None else graph.edges):
        yield GraphEdge(
            id=f"e-{source}-{target}",
            source=source,
            target=target,
            kind=GraphEdgeKind.DEPENDENCY,
            constraints=tuple(
                sorted(
                    graph.edges[source, target]["constraints"],
                    key=lambda c: (c.type.value, c.resource_id or "", c.shipment_id or ""),
                )
            ),
        )


def world_graph(world: World) -> WorldGraph:
    """Base network for GET /api/world/graph. Deterministic ids: `e-<source>-<target>`."""
    state = fork(world)
    graph = build_dependency_graph(world, state)
    nodes = [
        GraphNode(id=v.id, kind=GraphNodeKind.VEHICLE, label=f"{v.id} {v.type.value.lower()}")
        for v in sorted(world.vehicles, key=lambda v: v.id)
    ]
    nodes += [leg_node(world, state.legs[i]) for i in sorted(state.legs)]
    for s in sorted(world.shipments, key=lambda s: s.id):
        label = f"{s.id} {'cold' if s.requires_reefer else 'dry'}"
        if s.priority == Priority.CRITICAL:
            label += " · critical"
        nodes.append(GraphNode(id=s.id, kind=GraphNodeKind.SHIPMENT, label=label))

    edges = [
        GraphEdge(
            id=f"e-{lg.vehicle_id}-{lg.id}",
            source=lg.vehicle_id,
            target=lg.id,
            kind=GraphEdgeKind.ASSIGNMENT,
        )
        for lg in sorted(world.legs, key=lambda x: x.id)
    ]
    edges += [
        GraphEdge(id=f"e-{lg.id}-{s}", source=lg.id, target=s, kind=GraphEdgeKind.CARRIES)
        for lg in sorted(world.legs, key=lambda x: x.id)
        for s in sorted(lg.shipment_ids)
    ]
    edges += list(dependency_edges(graph))
    return WorldGraph(
        world_id=world.world_id, world_version=world.version, nodes=tuple(nodes), edges=tuple(edges)
    )
