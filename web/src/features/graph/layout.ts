/**
 * Deterministic left-to-right dagre layout: vehicles -> legs -> shipments, with leg -> leg
 * dependencies inside the leg column. Same input (ids) -> same positions.
 */
import { graphlib, layout } from '@dagrejs/dagre'

export const NODE_WIDTH = 232
export const NODE_HEIGHT = 84

export interface LayoutInput {
  nodes: readonly { id: string }[]
  edges: readonly { id: string; source: string; target: string }[]
}

export type Positions = Map<string, { x: number; y: number }>

/** Top-left positions (React Flow convention) for every node. */
export function layoutGraph(input: LayoutInput): Positions {
  const g = new graphlib.Graph({ multigraph: true })
  g.setGraph({ rankdir: 'LR', nodesep: 28, ranksep: 125, marginx: 16, marginy: 16 })
  g.setDefaultEdgeLabel(() => ({}))

  const ids = [...input.nodes].map((n) => n.id).sort()
  for (const id of ids) g.setNode(id, { width: NODE_WIDTH, height: NODE_HEIGHT })
  const known = new Set(ids)
  for (const e of [...input.edges].sort((a, b) => a.id.localeCompare(b.id))) {
    if (known.has(e.source) && known.has(e.target)) g.setEdge(e.source, e.target, {}, e.id)
  }

  layout(g)

  const positions: Positions = new Map()
  for (const id of ids) {
    const n = g.node(id)
    positions.set(id, { x: Math.round(n.x - NODE_WIDTH / 2), y: Math.round(n.y - NODE_HEIGHT / 2) })
  }
  return positions
}
