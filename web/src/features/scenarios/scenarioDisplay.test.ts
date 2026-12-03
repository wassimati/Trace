import { describe, expect, it } from 'vitest'
import type { RunView, ScenarioSummary } from '@/api/types'
import runViewFixture from '@/mocks/fixtures/run_view_completed.json'
import { costVsNoAction, describeAction, orderScenarios, rankedCount, verdict } from './scenarioDisplay'

const RUN = runViewFixture as RunView
const byId = (id: string) => [RUN.baseline!, ...RUN.candidates].find((s) => s.scenario_id === id)!
const withCost = (s: ScenarioSummary, objective_eur: number): ScenarioSummary => ({ ...s, metrics: { ...s.metrics, objective_eur } })

describe('describeAction', () => {
  it('words every action type plainly', () => {
    expect(describeAction({ type: 'TRANSFER_SHIPMENT', shipment_id: 'SH-21', from_leg: 'L-12', to_leg: 'L-14' })).toBe(
      'Transfer SH-21 from L-12 to L-14',
    )
    expect(describeAction({ type: 'HOLD_DEPARTURE', leg_id: 'L-30', minutes: 15 })).toBe('Hold L-30 for 15 min')
    expect(describeAction({ type: 'REASSIGN_LEGS', leg_ids: ['L-12', 'L-13'], vehicle_id: 'T-05', driver_id: 'D-03' })).toBe(
      'Reassign L-12, L-13 to T-05 with driver D-03',
    )
    expect(describeAction({ type: 'NO_ACTION' })).toBe('No action')
  })
})

describe('costVsNoAction', () => {
  const baseline = byId('sc-01')
  it('says how much a feasible plan saves or adds vs the baseline objective', () => {
    expect(costVsNoAction(byId('sc-03'), baseline)).toBe('saves €3,235 vs no action')
    expect(costVsNoAction(withCost(byId('sc-02'), 3500), baseline)).toBe('costs €200 more vs no action')
    expect(costVsNoAction(withCost(byId('sc-02'), 3300), baseline)).toBe('same cost as no action')
  })
  it('never compares an infeasible plan, the baseline itself, or without a baseline', () => {
    expect(costVsNoAction(byId('sc-04'), baseline)).toBeUndefined()
    expect(costVsNoAction(baseline, baseline)).toBeUndefined()
    expect(costVsNoAction(byId('sc-03'), null)).toBeUndefined()
  })
})

describe('orderScenarios and verdict', () => {
  it('puts the baseline first, then feasible plans by rank, infeasible last', () => {
    expect(orderScenarios(RUN).map((s) => s.scenario_id)).toEqual(['sc-01', 'sc-03', 'sc-02', 'sc-04'])
  })
  it('separates recommended, baseline, ranked lower and infeasible', () => {
    const ranked = rankedCount(orderScenarios(RUN))
    expect(ranked).toBe(3)
    expect(verdict(byId('sc-03'), RUN.recommendation, ranked)).toEqual({ kind: 'recommended', label: 'Recommended', rank: 'Rank 1 of 3' })
    expect(verdict(byId('sc-01'), RUN.recommendation, ranked).kind).toBe('baseline')
    expect(verdict(byId('sc-02'), RUN.recommendation, ranked).kind).toBe('ranked-lower')
    expect(verdict(byId('sc-04'), RUN.recommendation, ranked)).toEqual({ kind: 'infeasible', label: 'Infeasible' })
  })
})
