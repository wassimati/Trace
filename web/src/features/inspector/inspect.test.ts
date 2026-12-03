import { describe, expect, it } from 'vitest'
import { clone, fixtureCompound } from '@/features/graph/testing/fixtures'
import { causalChain, inspect } from './inspect'

describe('causalChain (VIS-04)', () => {
  it('uses the explicit CausalPath for SH-21', () => {
    const chain = causalChain(fixtureCompound, 'SH-21')
    expect(chain.events.map((e) => e.id)).toEqual(['ev-02', 'ev-10', 'ev-11', 'ev-12', 'ev-13', 'ev-15'])
    expect(chain.summary).toMatch(/SH-21 moved to L-14/)
    expect(chain.missingIds).toEqual([])
  })

  it('walks cause_event_id back to the root when there is no explicit path', () => {
    // SH-22 outcome cause ev-08 -> ev-07 -> ev-05 -> ev-04 (REASSIGN action, root).
    const chain = causalChain(fixtureCompound, 'SH-22')
    expect(chain.events.map((e) => e.id)).toEqual(['ev-04', 'ev-05', 'ev-07', 'ev-08'])
    expect(chain.summary).toBeNull()
  })

  it('reports evidence ids that do not resolve instead of hiding them', () => {
    const s = clone(fixtureCompound)
    s.result.causal_paths = [{ target_entity_id: 'SH-21', event_ids: ['ev-02', 'ev-99'], summary: 'x' }]
    const chain = causalChain(s, 'SH-21')
    expect(chain.events.map((e) => e.id)).toEqual(['ev-02'])
    expect(chain.missingIds).toEqual(['ev-99'])
  })

  it('stops on a cause cycle', () => {
    const s = clone(fixtureCompound)
    s.result.causal_paths = []
    s.result.events = s.result.events.map((e) =>
      e.id === 'ev-04' ? { ...e, cause_event_id: 'ev-08' } : e,
    )
    const chain = causalChain(s, 'SH-22')
    expect(chain.events).toHaveLength(4)
  })
})

describe('inspect', () => {
  it('returns leg timing for legs and outcome for shipments', () => {
    const leg = inspect(fixtureCompound, 'L-30')
    expect(leg.leg).toMatchObject({ load_start: 695, dep: 705, binding_constraint: 'HOLD' })
    expect(leg.shipment).toBeNull()
    const ship = inspect(fixtureCompound, 'SH-21')
    expect(ship.shipment).toMatchObject({ delivered_at: 795, deadline: 810 })
    expect(ship.leg).toBeNull()
  })
})
