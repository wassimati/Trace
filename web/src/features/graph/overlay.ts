/**
 * Scenario overlay (VIS-02): merge the base WorldGraph with one ScenarioDetail.
 * Pure functions — the graph, inspector and timeline all derive from the same scenario.
 */
import { isAffected } from './status'
import type { GraphEdge, GraphNode, NodeStatus, ScenarioDetail } from './types'

export interface ViewNode extends GraphNode {
  delay_min: number
  /** Exists only in the active scenario (ScenarioDetail.added_nodes). */
  added: boolean
  /** Simulated loading start / unload end from the scenario's LegTiming (legs only). */
  actual_start: number | null
  actual_end: number | null
}

export interface ViewEdge extends GraphEdge {
  /** Exists only in the active scenario (ScenarioDetail.added_edges). */
  added: boolean
}

export interface ViewGraph {
  nodes: ViewNode[]
  edges: ViewEdge[]
}

const byId = <T extends { id: string }>(a: T, b: T) => a.id.localeCompare(b.id)

/**
 * Base graph + scenario overlay. `statusOverride` (from the time cursor) replaces node
 * statuses after the overlay is applied. Output order is stable (sorted by id).
 */
export function applyScenario(
  base: { nodes: readonly GraphNode[]; edges: readonly GraphEdge[] },
  scenario: ScenarioDetail | null,
  statusOverride?: ReadonlyMap<string, NodeStatus>,
): ViewGraph {
  const nodeOverlay = new Map((scenario?.node_overlay ?? []).map((o) => [o.node_id, o]))
  const edgeOverlay = new Map((scenario?.edge_overlay ?? []).map((o) => [o.edge_id, o]))
  const timings = new Map((scenario?.result.leg_timings ?? []).map((t) => [t.leg_id, t]))

  const nodes: ViewNode[] = [
    ...base.nodes.map((n) => ({ ...n, added: false })),
    ...(scenario?.added_nodes ?? []).map((n) => ({ ...n, added: true })),
  ].map((n) => {
    const o = nodeOverlay.get(n.id)
    const t = n.kind === 'LEG' ? timings.get(n.id) : undefined
    const status = statusOverride?.get(n.id) ?? o?.status ?? n.status
    return {
      ...n,
      status,
      delay_min: o?.delay_min ?? 0,
      evidence_ids: o ? [...o.evidence_ids] : [...n.evidence_ids],
      actual_start: t?.load_start ?? null,
      actual_end: t?.unload_end ?? null,
    }
  })

  const nodeKind = new Map(nodes.map((n) => [n.id, n.kind]))
  const isVehicleAssignment = (e: GraphEdge) =>
    e.kind === 'ASSIGNMENT' && nodeKind.get(e.source) === 'VEHICLE'

  let edges: ViewEdge[] = [
    ...base.edges.map((e) => ({ ...e, added: false })),
    ...(scenario?.added_edges ?? []).map((e) => ({ ...e, added: true })),
  ]

  // A reassigned leg runs on the vehicle in its LegTiming: drop assignments from any other
  // vehicle and add the scenario's own assignment if the payload does not carry it already.
  for (const t of timings.values()) {
    if (nodeKind.get(t.leg_id) !== 'LEG' || nodeKind.get(t.vehicle_id) !== 'VEHICLE') continue
    edges = edges.filter(
      (e) => !(isVehicleAssignment(e) && e.target === t.leg_id && e.source !== t.vehicle_id),
    )
    const present = edges.some(
      (e) => isVehicleAssignment(e) && e.target === t.leg_id && e.source === t.vehicle_id,
    )
    if (!present) {
      edges.push({
        id: `e-${t.vehicle_id}-${t.leg_id}`,
        source: t.vehicle_id,
        target: t.leg_id,
        kind: 'ASSIGNMENT',
        constraints: [],
        active_delay_min: 0,
        binding: false,
        added: true,
      })
    }
  }

  const visible = edges
    .filter((e) => nodeKind.has(e.source) && nodeKind.has(e.target))
    .map((e) => {
      const o = edgeOverlay.get(e.id)
      return o ? { ...e, active_delay_min: o.active_delay_min, binding: o.binding } : e
    })

  return { nodes: nodes.sort(byId), edges: visible.sort(byId) }
}

/**
 * Affected-only filter: nodes whose status is not NORMAL, plus their direct neighbours for
 * context (e.g. the transfer partner of a delayed leg). Edges kept when both ends are kept.
 */
export function affectedSubgraph(graph: ViewGraph): ViewGraph {
  const core = new Set(graph.nodes.filter((n) => isAffected(n.status) || n.added).map((n) => n.id))
  const keep = new Set(core)
  for (const e of graph.edges) {
    if (core.has(e.source)) keep.add(e.target)
    if (core.has(e.target)) keep.add(e.source)
  }
  return {
    nodes: graph.nodes.filter((n) => keep.has(n.id)),
    edges: graph.edges.filter((e) => keep.has(e.source) && keep.has(e.target)),
  }
}
