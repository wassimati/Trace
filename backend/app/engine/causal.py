"""Evidence events, causal paths and graph overlays. Ticket SYS-04.

The simulator records raw events with internal keys while it schedules; `EventLog.finalize`
sorts them by simulation time (ties by a fixed type order, then entity) and assigns stable ids
`ev-01`, `ev-02`, ... so identical inputs always give identical evidence ids.

`CausalPath`s follow `cause_event_id` links from an outcome back to its root (the incident or
an applied action). Overlays for the graph are derived from the same SimulationResult.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from operator import attrgetter

from app.domain.events import DetailValue, SimulationEvent, SimulationEventType
from app.domain.results import (
    CausalPath,
    EdgeOverlay,
    GraphEdge,
    GraphEdgeKind,
    GraphNode,
    GraphNodeKind,
    LegStatus,
    NodeOverlay,
    NodeStatus,
    ShipmentStatus,
    SimulationResult,
    WorldGraph,
)
from app.domain.world import ConstraintType
from app.engine.memo import ResultMemo, items_key

E = SimulationEventType

_TYPE_ORDER = {
    t: n
    for n, t in enumerate(
        (
            E.INCIDENT_APPLIED,
            E.ACTION_APPLIED,
            E.VEHICLE_AVAILABLE,
            E.LEG_CANCELLED,
            E.LEG_ARRIVED,
            E.LEG_UNLOADED,
            E.TRANSFER_READY,
            E.DEADHEAD_STARTED,
            E.LEG_LOADING_STARTED,
            E.LEG_DEPARTED,
            E.CONNECTION_MISSED,
            E.SHIPMENT_DELIVERED,
            E.SHIPMENT_UNFULFILLED,
        )
    )
}
ROOT_TYPES = {E.INCIDENT_APPLIED, E.ACTION_APPLIED}
_ORDER = attrgetter("order")


def hhmm(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


@dataclass(slots=True)
class _Raw:
    key: str
    t: int
    type: SimulationEventType
    entity_id: str
    cause: str | None
    detail: dict[str, DetailValue]
    order: tuple = ()
    """Sort key of `EventLog.finalize`, computed once when the event is recorded."""


@dataclass
class EventLog:
    raw: dict[str, _Raw] = field(default_factory=dict)
    ids: dict[str, str] = field(default_factory=dict)

    def add(
        self,
        key: str,
        t: int,
        type_: SimulationEventType,
        entity_id: str,
        cause: str | None = None,
        **detail: DetailValue,
    ) -> str:
        facts = {k: v for k, v in sorted(detail.items()) if v is not None}
        order = (t, _TYPE_ORDER[type_], entity_id, key)
        self.raw[key] = _Raw(key, t, type_, entity_id, cause, facts, order)
        return key

    def _order(self) -> list[_Raw]:
        ordered = sorted(self.raw.values(), key=_ORDER)
        width = max(2, len(str(len(ordered))))
        self.ids = {r.key: f"ev-{n:0{width}d}" for n, r in enumerate(ordered, start=1)}
        return ordered

    def finalize(self) -> tuple[SimulationEvent, ...]:
        return tuple(
            SimulationEvent(
                id=self.ids[r.key],
                t=r.t,
                type=r.type,
                entity_id=r.entity_id,
                cause_event_id=self.ids.get(r.cause) if r.cause else None,
                detail=r.detail,
            )
            for r in self._order()
        )

    def finalize_shared(self, memo: ResultMemo) -> tuple[tuple[SimulationEvent, ...], list]:
        """`finalize()` through `memo`: (events, their canonical JSON texts). An event whose
        every field equals one built earlier is that same immutable instance."""
        events, texts = [], []
        table = memo.events
        found = table.items.get
        ordered = self._order()
        ids = self.ids
        for r in ordered:
            eid = ids[r.key]
            cause = ids.get(r.cause) if r.cause else None
            key = (
                eid,
                r.t,
                r.type,
                r.entity_id,
                cause,
                type(r.t),
                type(r.type),
                type(r.entity_id),
                type(cause),
                items_key(r.detail),
            )
            hit = found(key) or table.put(
                key,
                SimulationEvent(
                    id=eid,
                    t=r.t,
                    type=r.type,
                    entity_id=r.entity_id,
                    cause_event_id=cause,
                    detail=r.detail,
                ),
            )
            events.append(hit[0])
            texts.append(hit[1])
        return tuple(events), texts

    def id_of(self, key: str | None) -> str | None:
        return self.ids.get(key) if key else None


def chain(
    events: tuple[SimulationEvent, ...],
    last_id: str,
    by_id: dict[str, SimulationEvent] | None = None,
) -> list[SimulationEvent]:
    """Events from the root cause to `last_id`, following cause links. Pass `by_id` (the
    events indexed by id) when calling this for many targets of one result (ENG-03 profile:
    rebuilding it per call made causal paths quadratic in events x targets)."""
    if by_id is None:
        by_id = {e.id: e for e in events}
    out: list[SimulationEvent] = []
    seen: set[str] = set()
    current: str | None = last_id
    while current and current not in seen and current in by_id:
        seen.add(current)
        out.append(by_id[current])
        current = by_id[current].cause_event_id
    return list(reversed(out))


_INCIDENT_WORDS = {
    "DRIVER_UNAVAILABLE": "unavailable",
    "LEG_DELAY": "delayed",
    "SITE_DISRUPTION": "closed",
}


def _incident_word(root: SimulationEvent) -> str:
    return _INCIDENT_WORDS.get(str(root.detail.get("incident_type")), "breakdown")


def causal_paths(
    events: tuple[SimulationEvent, ...], targets: list[tuple[str, str, str]]
) -> tuple[CausalPath, ...]:
    """targets: (entity_id, outcome event id, outcome text). Kept only if rooted in a cause."""
    paths = []
    by_id = {e.id: e for e in events}
    for entity_id, event_id, text in targets:
        steps = chain(events, event_id, by_id)
        if len(steps) < 2 or steps[0].type not in ROOT_TYPES:
            continue
        root = steps[0]
        origin = (
            f"{root.entity_id} {_incident_word(root)} at {hhmm(root.t)}"
            if root.type == E.INCIDENT_APPLIED
            else f"{root.detail.get('action')} on {root.entity_id}"
        )
        paths.append(
            CausalPath(
                target_entity_id=entity_id,
                event_ids=tuple(s.id for s in steps),
                summary=f"{origin} → {text}"[:300],
            )
        )
    return tuple(paths)


# --------------------------------------------------------------------------- overlays


@dataclass(frozen=True)
class Overlay:
    node_overlay: tuple[NodeOverlay, ...]
    edge_overlay: tuple[EdgeOverlay, ...]
    added_nodes: tuple[GraphNode, ...]
    added_edges: tuple[GraphEdge, ...]


def _first(events, entity_id: str, types: set[SimulationEventType]) -> str | None:
    return next((e.id for e in events if e.entity_id == entity_id and e.type in types), None)


def scenario_overlay(
    base: WorldGraph,
    result: SimulationResult,
    baseline: SimulationResult | None,
    root_vehicle_id: str,
    scenario_edges: tuple[GraphEdge, ...] = (),
) -> Overlay:
    """Node/edge overlay of one scenario against the base graph.

    RECOVERED = on time here but delayed, cancelled, late or unfulfilled in the baseline.
    `scenario_edges` are the dependency edges of the scenario's own graph (after actions).
    """
    events = result.events
    base_ids = {n.id for n in base.nodes}
    base_edges = {e.id for e in base.edges}
    bad_legs = (
        {t.leg_id for t in baseline.leg_timings if t.status != LegStatus.ON_TIME}
        if baseline
        else set()
    )
    bad_ships = (
        {
            o.shipment_id
            for o in baseline.shipment_outcomes
            if o.status != ShipmentStatus.DELIVERED_ON_TIME
        }
        if baseline
        else set()
    )

    nodes: list[NodeOverlay] = []
    incident = _first(events, root_vehicle_id, {E.INCIDENT_APPLIED})
    nodes.append(
        NodeOverlay(
            node_id=root_vehicle_id,
            status=NodeStatus.ROOT,
            evidence_ids=(incident,) if incident else (),
        )
    )
    added_nodes: list[GraphNode] = []
    for t in sorted(result.leg_timings, key=lambda x: x.leg_id):
        ev = _first(events, t.leg_id, {E.LEG_CANCELLED, E.LEG_LOADING_STARTED, E.DEADHEAD_STARTED})
        evidence = (ev,) if ev else ()
        if t.leg_id not in base_ids:  # inserted DEADHEAD
            added_nodes.append(
                GraphNode(
                    id=t.leg_id,
                    kind=GraphNodeKind.LEG,
                    label=f"{t.leg_id} deadhead {t.vehicle_id}"[:80],
                    planned_start=t.load_start,
                    planned_end=t.unload_end,
                    evidence_ids=evidence,
                )
            )
            continue
        if t.status == LegStatus.CANCELLED:
            status = NodeStatus.CANCELLED
        elif t.status == LegStatus.DELAYED:
            status = NodeStatus.DELAYED
        elif t.leg_id in bad_legs:
            status = NodeStatus.RECOVERED
        else:
            continue
        nodes.append(
            NodeOverlay(
                node_id=t.leg_id, status=status, delay_min=t.delay_min, evidence_ids=evidence
            )
        )
    for o in sorted(result.shipment_outcomes, key=lambda x: x.shipment_id):
        if o.status == ShipmentStatus.UNFULFILLED:
            status = NodeStatus.MISSED
        elif o.status == ShipmentStatus.DELIVERED_LATE:
            status = NodeStatus.DELAYED
        elif o.shipment_id in bad_ships:
            status = NodeStatus.RECOVERED
        else:
            continue
        nodes.append(
            NodeOverlay(
                node_id=o.shipment_id,
                status=status,
                delay_min=o.late_min,
                evidence_ids=(o.cause_event_id,) if o.cause_event_id else (),
            )
        )

    timings = {t.leg_id: t for t in result.leg_timings}
    edge_overlay: list[EdgeOverlay] = []
    added_edges: list[GraphEdge] = []
    for edge in sorted(scenario_edges, key=lambda e: e.id):
        target = timings.get(edge.target)
        binding = False
        for c in edge.constraints:
            if c.type == ConstraintType.TRANSFER:
                ready = _transfer(events, c.shipment_id, edge.target)
                binding = binding or (
                    ready is not None
                    and (not ready["made"] or bool(target and target.delay_min > 0))
                )
            elif target and target.binding_constraint == c.type.value:
                binding = True
        delay = target.delay_min if target and binding else 0
        if edge.id in base_edges:
            if binding or delay:
                edge_overlay.append(
                    EdgeOverlay(edge_id=edge.id, active_delay_min=delay, binding=binding)
                )
        else:
            added_edges.append(
                edge.model_copy(update={"active_delay_min": delay, "binding": binding})
            )
    # Cargo moved by a transfer: show the new leg -> shipment relation.
    carried = {(e.source, e.target) for e in base.edges if e.kind == GraphEdgeKind.CARRIES}
    for ev in events:
        if ev.type == E.ACTION_APPLIED and ev.detail.get("action") == "TRANSFER_SHIPMENT":
            pair = (str(ev.detail["to_leg"]), ev.entity_id)
            if pair not in carried:
                added_edges.append(
                    GraphEdge(
                        id=f"e-{pair[0]}-{pair[1]}",
                        source=pair[0],
                        target=pair[1],
                        kind=GraphEdgeKind.CARRIES,
                    )
                )
    return Overlay(
        tuple(nodes),
        tuple(edge_overlay),
        tuple(added_nodes),
        tuple(sorted(added_edges, key=lambda e: e.id)),
    )


def _transfer(events, shipment_id: str | None, to_leg: str) -> dict | None:
    for e in events:
        if (
            e.type == E.TRANSFER_READY
            and e.entity_id == shipment_id
            and e.detail.get("to_leg") == to_leg
        ):
            return e.detail
    return None
