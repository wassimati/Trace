import { describe, expect, it } from 'vitest'
import type { BenchmarkReport } from '@/api/types'
import { aiSentence, caseLabel, caseRows, cellOf, compare, hasAi, intakeSummary } from './benchmark'

/** Hand-written test report (not engine output): small numbers chosen to exercise each branch. */
const report: BenchmarkReport = {
  run_id: '20261205T163043Z',
  origin: 'ENGINE',
  model: 'test-model',
  meta: null,
  cases: {
    demo: { no_action: { objective_eur: 300 }, search: { objective_eur: 50 }, search_expanded: { objective_eur: 50 }, llm: { objective_eur: 80 } },
    heldout_slow: { no_action: { objective_eur: 100 }, search: { objective_eur: 40 }, search_expanded: { objective_eur: 30 }, llm: { objective_eur: 40 } },
    stuck: { no_action: { objective_eur: 300 }, greedy: { result: 'no feasible plan' }, search: { objective_eur: 300 }, llm: { objective_eur: 200, feasible: false } },
  },
  intake: { a: { ok: true }, b: { ok: false }, c: { ok: true } },
}

describe('benchmark reading', () => {
  it('reads a cost, no feasible plan, or a missing approach', () => {
    expect(cellOf({ objective_eur: 65 })).toEqual({ kind: 'cost', eur: 65 })
    expect(cellOf({ result: 'no feasible plan' })).toEqual({ kind: 'none' })
    expect(cellOf({ objective_eur: 10, feasible: false })).toEqual({ kind: 'none' })
    expect(cellOf(undefined)).toEqual({ kind: 'missing' })
  })

  it('labels cases in words and marks held-out ones', () => {
    expect(caseLabel('demo')).toBe('The demo breakdown')
    expect(caseLabel('heldout_slow_transfer')).toBe('Slow transfer')
    expect(caseLabel('no_dry_truck')).toBe('No dry truck')
    const rows = caseRows(report)
    expect(rows.map((r) => [r.label, r.heldOut, r.best])).toEqual([
      ['The demo breakdown', false, 50],
      ['Slow', true, 30],
      ['Stuck', false, 300],
    ])
    expect(rows[2]!.cells.greedy).toEqual({ kind: 'none' })
    expect(rows[0]!.cells.greedy).toEqual({ kind: 'missing' })
  })

  it('counts only cases where both approaches found a plan', () => {
    const rows = caseRows(report)
    expect(compare(rows, 'llm', 'search')).toEqual({ cases: 3, compared: 2, cheaper: 0, same: 1, dearer: 1 })
    expect(compare(rows, 'search_expanded', 'search')).toEqual({ cases: 3, compared: 2, cheaper: 1, same: 1, dearer: 0 })
    expect(hasAi(rows)).toBe(true)
  })

  it('says it in one sentence counted from the table', () => {
    expect(aiSentence({ cases: 3, compared: 2, cheaper: 0, same: 1, dearer: 1 })).toBe(
      "Of the 2 test cases where both found a plan, the AI's best idea was cheaper than TRACE's search in 0, as cheap in 1 and more expensive in 1. " +
        'The AI never beat the search: its value is extra ideas, all checked, not better answers. ' +
        'In the other case, at least one of them found no workable plan.',
    )
    expect(aiSentence({ cases: 2, compared: 2, cheaper: 1, same: 0, dearer: 1 })).not.toMatch(/never beat/)
  })

  it('counts written reports handled as expected', () => {
    expect(intakeSummary(report)).toEqual({ total: 3, correct: 2 })
  })
})
