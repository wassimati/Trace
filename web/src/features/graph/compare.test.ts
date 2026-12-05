import { describe, expect, it } from 'vitest'
import type { ScenarioSummary } from '@/api/types'
import { pickComparison, verdict } from './compare'

const metrics = (m: Partial<ScenarioSummary['metrics']> = {}): ScenarioSummary['metrics'] => ({
  objective_eur: 0,
  action_cost_eur: 0,
  penalty_eur: 0,
  on_time: 0,
  late: 0,
  unfulfilled: 0,
  critical_breaches: 0,
  hard_violations: 0,
  ...m,
})

const scenario = (id: string, source: ScenarioSummary['source'], feasible = true): ScenarioSummary => ({
  scenario_id: id,
  plan_id: `P-${id}`,
  label: id,
  source,
  origin: 'ENGINE',
  feasible,
  metrics: metrics(),
  rank: feasible ? 1 : null,
  rejection_reason: null,
})

// Shapes of the real demo run: no action, greedy (T-02 runs L-12), search (recommended).
const none = scenario('sc-none', 'NO_ACTION')
const greedy = scenario('sc-greedy', 'GREEDY')
const search = scenario('sc-search', 'SEARCH')

describe('pickComparison', () => {
  it('puts the quick fix (greedy) next to the recommendation', () => {
    expect(pickComparison([none, greedy, search], 'sc-search')).toEqual({
      left: greedy,
      leftKind: 'quick-fix',
      right: search,
    })
  })

  it('falls back to doing nothing when the recommendation is the greedy plan itself', () => {
    expect(pickComparison([none, greedy, search], 'sc-greedy')).toEqual({
      left: none,
      leftKind: 'no-action',
      right: greedy,
    })
  })

  it('ignores an infeasible greedy plan', () => {
    const bad = scenario('sc-greedy', 'GREEDY', false)
    expect(pickComparison([none, bad, search], 'sc-search')?.leftKind).toBe('no-action')
  })

  it('returns null without a feasible recommendation or anything to compare with', () => {
    expect(pickComparison([none, greedy, search], null)).toBeNull()
    expect(pickComparison([none, greedy, search], 'sc-unknown')).toBeNull()
    expect(pickComparison([search], 'sc-search')).toBeNull()
  })
})

describe('verdict', () => {
  it('describes the quick fix of the demo run: one critical shipment late', () => {
    expect(verdict(metrics({ objective_eur: 1660, late: 1, critical_breaches: 1 }))).toEqual([
      { text: '1 critical delivery broken', tone: 'danger' },
      { text: '1 shipment late', tone: 'warning' },
    ])
  })

  it('says so when nothing goes wrong', () => {
    expect(verdict(metrics({ objective_eur: 65 }))).toEqual([{ text: 'Nothing late or missed', tone: 'success' }])
  })

  it('puts the worst first and pluralises', () => {
    expect(verdict(metrics({ late: 2, unfulfilled: 1, critical_breaches: 2 })).map((v) => v.text)).toEqual([
      '2 critical deliveries broken',
      '1 shipment not delivered',
      '2 shipments late',
    ])
  })
})
