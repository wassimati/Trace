import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { ConstraintList } from './ConstraintEdge'
import { constraintLabel, constraintLabels } from './constraints'
import { NodeCardBody } from './GraphNodeCard'
import { NODE_HEIGHT, NODE_WIDTH, layoutGraph } from './layout'
import { affectedSubgraph, applyScenario, type ViewEdge } from './overlay'
import { clone, fixtureCompound, fixtureGraph, fixtureMultiEdge } from './testing/fixtures'

describe('layoutGraph (VIS-01)', () => {
  it('positions every node, deterministically', () => {
    const a = layoutGraph(fixtureGraph)
    const b = layoutGraph(fixtureGraph)
    expect([...a.keys()].sort()).toEqual(fixtureGraph.nodes.map((n) => n.id).sort())
    expect([...a.entries()]).toEqual([...b.entries()])
    for (const p of a.values()) {
      expect(Number.isFinite(p.x) && Number.isFinite(p.y)).toBe(true)
    }
  })

  it('lays out left to right: vehicle -> leg -> dependent leg -> shipment', () => {
    const p = layoutGraph(fixtureGraph)
    const x = (id: string) => p.get(id)!.x
    expect(x('T-07')).toBeLessThan(x('L-12'))
    expect(x('L-12')).toBeLessThan(x('L-30'))
    expect(x('L-30')).toBeLessThan(x('SH-21'))
  })

  it('does not overlap nodes in the same column', () => {
    const p = [...layoutGraph(fixtureGraph).values()]
    for (const [i, a] of p.entries()) {
      for (const b of p.slice(i + 1)) {
        const overlapX = Math.abs(a.x - b.x) < NODE_WIDTH
        const overlapY = Math.abs(a.y - b.y) < NODE_HEIGHT
        expect(overlapX && overlapY).toBe(false)
      }
    }
  })

  it('ignores edges whose endpoints are not in the graph', () => {
    const p = layoutGraph({
      nodes: [{ id: 'A' }],
      edges: [{ id: 'e', source: 'A', target: 'GHOST' }],
    })
    expect([...p.keys()]).toEqual(['A'])
  })
})

describe('constraint labels (VIS-01: never collapse constraint types)', () => {
  it('labels each constraint with type, subject and gap', () => {
    expect(constraintLabel({ type: 'TRANSFER', gap_min: 20, shipment_id: 'SH-21', resource_id: null })).toBe(
      'Transfer · SH-21 · 20m',
    )
  })

  it('keeps both constraints of a multi-constraint edge, in stable order', () => {
    expect(constraintLabels(fixtureMultiEdge.constraints)).toEqual([
      'Driver · D-03 · 5m',
      'Vehicle · T-07 · 10m',
    ])
  })

  it('renders every constraint of a DEPENDENCY edge as its own line', () => {
    const edge: ViewEdge = {
      id: 'e-L-12-L-18',
      source: fixtureMultiEdge.source,
      target: fixtureMultiEdge.target,
      kind: 'DEPENDENCY',
      constraints: fixtureMultiEdge.constraints,
      active_delay_min: 0,
      binding: false,
      added: false,
    }
    render(<ConstraintList edge={edge} />)
    const items = screen.getByTestId('edge-constraints-e-L-12-L-18').querySelectorAll('li')
    expect([...items].map((li) => li.textContent)).toEqual(['Driver · D-03 · 5m', 'Vehicle · T-07 · 10m'])
  })
})

describe('applyScenario (VIS-02)', () => {
  it('returns the base graph unchanged without a scenario', () => {
    const v = applyScenario(fixtureGraph, null)
    expect(v.nodes).toHaveLength(fixtureGraph.nodes.length)
    expect(v.edges).toHaveLength(fixtureGraph.edges.length)
    expect(v.nodes.every((n) => n.status === 'NORMAL' && !n.added)).toBe(true)
  })

  it('applies node overlay statuses, delays and evidence from the scenario', () => {
    const v = applyScenario(fixtureGraph, fixtureCompound)
    const n = (id: string) => v.nodes.find((x) => x.id === id)!
    expect(n('T-07').status).toBe('ROOT')
    expect(n('L-30')).toMatchObject({ status: 'DELAYED', delay_min: 15, evidence_ids: ['ev-12'] })
    expect(n('SH-21').status).toBe('RECOVERED')
    expect(n('SH-50').status).toBe('NORMAL')
  })

  it('adds scenario-only edges and flags them', () => {
    const v = applyScenario(fixtureGraph, fixtureCompound)
    const added = v.edges.filter((e) => e.added)
    expect(added.map((e) => e.id)).toEqual(['e-L-14-L-30'])
    expect(added[0]!.binding).toBe(true)
  })

  it('applies edge overlays by edge id', () => {
    const scenario = clone(fixtureCompound)
    scenario.edge_overlay = [{ edge_id: 'e-L-12-L-30', active_delay_min: 80, binding: true }]
    const e = applyScenario(fixtureGraph, scenario).edges.find((x) => x.id === 'e-L-12-L-30')!
    expect(e).toMatchObject({ active_delay_min: 80, binding: true })
  })

  it('lets the time-cursor override win over the overlay', () => {
    const v = applyScenario(fixtureGraph, fixtureCompound, new Map([['T-07', 'NORMAL' as const]]))
    expect(v.nodes.find((x) => x.id === 'T-07')!.status).toBe('NORMAL')
  })

  it('never mutates its inputs', () => {
    const graph = clone(fixtureGraph)
    const scenario = clone(fixtureCompound)
    applyScenario(graph, scenario)
    expect(graph).toEqual(fixtureGraph)
    expect(scenario).toEqual(fixtureCompound)
  })
})

describe('affectedSubgraph (affected-only filter)', () => {
  it('keeps affected nodes plus direct context, drops unrelated ones', () => {
    const v = affectedSubgraph(applyScenario(fixtureGraph, fixtureCompound))
    const ids = v.nodes.map((n) => n.id)
    for (const id of ['T-07', 'L-12', 'L-30', 'SH-21', 'L-14']) expect(ids).toContain(id)
    for (const id of ['SH-50', 'L-25', 'T-02']) expect(ids).not.toContain(id)
    const kept = new Set(ids)
    expect(v.edges.every((e) => kept.has(e.source) && kept.has(e.target))).toBe(true)
  })

  it('is empty for an unaffected base world', () => {
    expect(affectedSubgraph(applyScenario(fixtureGraph, null)).nodes).toEqual([])
  })
})

describe('NodeCardBody', () => {
  it('shows the status as text and icon, not colour alone', () => {
    const v = applyScenario(fixtureGraph, fixtureCompound)
    render(<NodeCardBody node={v.nodes.find((n) => n.id === 'L-30')!} selected={false} />)
    const card = screen.getByTestId('graph-node-L-30')
    expect(card).toHaveAttribute('data-status', 'DELAYED')
    expect(card).toHaveTextContent('Delayed')
    expect(card).toHaveTextContent('+15m')
    expect(card).toHaveTextContent('11:20–13:00')
    expect(card.querySelector('svg')).not.toBeNull()
  })
})
