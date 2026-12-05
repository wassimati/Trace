/**
 * Chain-reaction story (UX): reads the overlaid view and says, in plain words, where the
 * disruption started and what it reached. Pure functions over `ViewGraph`.
 *
 * Honesty: nothing here is estimated. Every count is a tally of node statuses that the
 * engine produced (scenario overlay) or that the replay cursor derived from engine events.
 */
import type { ViewEdge, ViewGraph, ViewNode } from './overlay'
import { isAffected } from './status'

/** root = where the disruption started; chain = reached by it; context = background. */
export type ChainRole = 'root' | 'chain' | 'context'

export function chainRole(node: Pick<ViewNode, 'status' | 'added'>): ChainRole {
  if (node.status === 'ROOT') return 'root'
  return isAffected(node.status) || node.added ? 'chain' : 'context'
}

/** True when an edge joins two nodes of the chain (root included). */
export function isChainEdge(edge: Pick<ViewEdge, 'source' | 'target'>, roles: ReadonlyMap<string, ChainRole>): boolean {
  const a = roles.get(edge.source)
  const b = roles.get(edge.target)
  return a !== undefined && b !== undefined && a !== 'context' && b !== 'context'
}

export interface ChainStory {
  /** Nodes marked ROOT, sorted by id (normally one: the failed vehicle). */
  roots: ViewNode[]
  routes: { delayed: number; atRisk: number; cancelled: number; recovered: number; added: number }
  shipments: { late: number; missed: number; atRisk: number; protected: number }
  /** True when at least one node is part of the chain (root or affected). */
  hasChain: boolean
}

export function chainStory(view: ViewGraph): ChainStory {
  const story: ChainStory = {
    roots: [],
    routes: { delayed: 0, atRisk: 0, cancelled: 0, recovered: 0, added: 0 },
    shipments: { late: 0, missed: 0, atRisk: 0, protected: 0 },
    hasChain: false,
  }
  for (const n of view.nodes) {
    const role = chainRole(n)
    if (role === 'context') continue
    story.hasChain = true
    if (role === 'root') {
      story.roots.push(n)
      continue
    }
    if (n.kind === 'LEG') {
      if (n.added) story.routes.added += 1
      else if (n.status === 'DELAYED') story.routes.delayed += 1
      else if (n.status === 'AT_RISK') story.routes.atRisk += 1
      else if (n.status === 'CANCELLED') story.routes.cancelled += 1
      else if (n.status === 'RECOVERED') story.routes.recovered += 1
    } else if (n.kind === 'SHIPMENT') {
      if (n.status === 'DELAYED') story.shipments.late += 1
      else if (n.status === 'MISSED' || n.status === 'CANCELLED') story.shipments.missed += 1
      else if (n.status === 'AT_RISK') story.shipments.atRisk += 1
      else if (n.status === 'RECOVERED') story.shipments.protected += 1
    }
  }
  story.roots.sort((a, b) => a.id.localeCompare(b.id))
  return story
}

export type StoryTone = 'danger' | 'warning' | 'success' | 'info'

export interface StoryStep {
  text: string
  tone: StoryTone
}

const count = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`

/**
 * The consequences, in the order a dispatcher reads them: routes first, then shipments,
 * bad news before good news. Zero counts are left out.
 */
export function storySteps(story: ChainStory): StoryStep[] {
  const { routes: t, shipments: s } = story
  const steps: (StoryStep | false)[] = [
    t.cancelled > 0 && { text: `${count(t.cancelled, 'route', 'routes')} cancelled`, tone: 'danger' },
    t.delayed > 0 && { text: `${count(t.delayed, 'route', 'routes')} delayed`, tone: 'warning' },
    t.atRisk > 0 && { text: `${count(t.atRisk, 'route', 'routes')} at risk`, tone: 'warning' },
    s.missed > 0 && { text: `${count(s.missed, 'shipment', 'shipments')} not delivered`, tone: 'danger' },
    s.late > 0 && { text: `${count(s.late, 'shipment', 'shipments')} late`, tone: 'warning' },
    s.atRisk > 0 && { text: `${count(s.atRisk, 'shipment', 'shipments')} at risk`, tone: 'warning' },
    t.recovered > 0 && { text: `${count(t.recovered, 'route', 'routes')} back on time`, tone: 'success' },
    s.protected > 0 && { text: `${count(s.protected, 'shipment', 'shipments')} protected`, tone: 'success' },
    t.added > 0 && { text: `${count(t.added, 'extra route', 'extra routes')} added by the plan`, tone: 'info' },
  ]
  return steps.filter((x): x is StoryStep => x !== false)
}
