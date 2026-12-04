import { describe, expect, it } from 'vitest'
import type { World, WorldGraph } from '@/api/types'
import graph from '@/mocks/fixtures/world_graph.json'
import seedWorld from '@/mocks/local/world_demo_mini.json'
import { fleetSummary, indexWorld, inSentence, labelFor, labelIdsIn, plainGraph } from './labels'

const world = seedWorld as unknown as World
const w = indexWorld(world)

describe('labels', () => {
  it('names each id with what it is, from the world', () => {
    expect(labelFor('T-07', w)).toEqual({ kind: 'truck', id: 'T-07', title: 'Truck T-07', detail: 'Refrigerated · North Hub' })
    expect(labelFor('T-05', w).detail).toBe('Dry · North Hub')
    expect(labelFor('L-30', w)).toMatchObject({ kind: 'route', title: 'Route L-30', detail: 'South Hub → East Clinic · departs 11:30' })
    expect(labelFor('SH-21', w)).toMatchObject({ kind: 'shipment', title: 'Shipment SH-21', detail: 'Cold, critical, for East Clinic · due 13:30' })
  })

  it('never returns a bare id for a known prefix, even outside the world', () => {
    expect(labelFor('T-99', w)).toEqual({ kind: 'truck', id: 'T-99', title: 'Truck T-99' })
    expect(labelFor('D-03', undefined).title).toBe('Driver D-03')
    expect(labelFor('XYZ', w)).toEqual({ kind: 'unknown', id: 'XYZ', title: 'XYZ' })
  })

  it('labels the ids inside engine text', () => {
    expect(inSentence('T-05', w)).toBe('truck T-05 (dry)')
    expect(labelIdsIn('SH-21 requires a reefer; T-05 is DRY.', w)).toBe(
      'shipment SH-21 (cold, critical, for East Clinic) requires a reefer; truck T-05 (dry) is DRY.',
    )
  })

  it('counts the fleet from the world', () => {
    expect(fleetSummary(world)).toEqual({ trucks: 5, refrigerated: 4, dry: 1, routes: 4, shipments: 4, critical: 2, sites: 3 })
  })

  it('relabels graph nodes in words and keeps the graph otherwise unchanged', () => {
    const g = graph as unknown as WorldGraph
    const plain = plainGraph(g, w)
    expect(plain.edges).toBe(g.edges)
    expect(plain.nodes.map((n) => n.id)).toEqual(g.nodes.map((n) => n.id))
    const label = (id: string) => plain.nodes.find((n) => n.id === id)!.label
    expect(label('T-07')).toBe('Truck T-07 · refrigerated')
    expect(label('L-30')).toBe('Route L-30 · South Hub → East Clinic')
    expect(label('SH-21')).toBe('Shipment SH-21 · cold, critical, for East Clinic')
  })
})
