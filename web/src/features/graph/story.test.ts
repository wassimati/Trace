import { describe, expect, it } from 'vitest'
import { applyScenario, type ViewGraph, type ViewNode } from './overlay'
import { chainRole, chainStory, isChainEdge, storySteps } from './story'
import { fixtureCompound, fixtureGraph } from './testing/fixtures'

const node = (id: string, kind: ViewNode['kind'], status: ViewNode['status'], added = false): ViewNode => ({
  id,
  kind,
  label: `${id} label`,
  status,
  evidence_ids: [],
  delay_min: 0,
  added,
  actual_start: null,
  actual_end: null,
})

describe('chainRole', () => {
  it('marks ROOT as root, affected or scenario-only nodes as chain, the rest as context', () => {
    expect(chainRole({ status: 'ROOT', added: false })).toBe('root')
    expect(chainRole({ status: 'DELAYED', added: false })).toBe('chain')
    expect(chainRole({ status: 'RECOVERED', added: false })).toBe('chain')
    expect(chainRole({ status: 'NORMAL', added: true })).toBe('chain')
    expect(chainRole({ status: 'NORMAL', added: false })).toBe('context')
  })
})

describe('isChainEdge', () => {
  const roles = new Map([
    ['T', 'root'],
    ['L', 'chain'],
    ['X', 'context'],
  ] as const)
  it('is true only when both ends are root or chain', () => {
    expect(isChainEdge({ source: 'T', target: 'L' }, roles)).toBe(true)
    expect(isChainEdge({ source: 'L', target: 'X' }, roles)).toBe(false)
    expect(isChainEdge({ source: 'L', target: 'GHOST' }, roles)).toBe(false)
  })
})

describe('chainStory', () => {
  it('has no chain on the base world', () => {
    const story = chainStory(applyScenario(fixtureGraph, null))
    expect(story.hasChain).toBe(false)
    expect(story.roots).toEqual([])
    expect(storySteps(story)).toEqual([])
  })

  it('tells the compound fixture scenario from its overlay statuses', () => {
    // Overlay: T-07 ROOT, L-12 RECOVERED, L-30 DELAYED, SH-21 RECOVERED.
    const story = chainStory(applyScenario(fixtureGraph, fixtureCompound))
    expect(story.roots.map((r) => r.id)).toEqual(['T-07'])
    expect(story.routes).toMatchObject({ delayed: 1, recovered: 1, cancelled: 0 })
    expect(story.shipments).toMatchObject({ late: 0, missed: 0, protected: 1 })
    expect(storySteps(story).map((s) => s.text)).toEqual([
      '1 route delayed',
      '1 route back on time',
      '1 shipment protected',
    ])
  })

  it('counts every status by kind, bad news first, and pluralises', () => {
    const view: ViewGraph = {
      nodes: [
        node('T-1', 'VEHICLE', 'ROOT'),
        node('L-1', 'LEG', 'CANCELLED'),
        node('L-2', 'LEG', 'DELAYED'),
        node('L-3', 'LEG', 'DELAYED'),
        node('L-9', 'LEG', 'NORMAL', true),
        node('S-1', 'SHIPMENT', 'MISSED'),
        node('S-2', 'SHIPMENT', 'DELAYED'),
        node('S-3', 'SHIPMENT', 'NORMAL'),
      ],
      edges: [],
    }
    const steps = storySteps(chainStory(view))
    expect(steps.map((s) => s.text)).toEqual([
      '1 route cancelled',
      '2 routes delayed',
      '1 shipment not delivered',
      '1 shipment late',
      '1 extra route added by the plan',
    ])
    expect(steps.map((s) => s.tone)).toEqual(['danger', 'warning', 'danger', 'warning', 'info'])
  })
})
