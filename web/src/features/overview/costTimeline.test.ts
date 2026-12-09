import { describe, expect, it } from 'vitest'
import type { ScenarioDetail } from '@/api/types'
import baseline from '@/mocks/local/scenario_detail_baseline.json'
import greedy from '@/mocks/local/scenario_detail_greedy.json'
import compound from '@/mocks/fixtures/scenario_detail_compound.json'
import { costTimeline, endsAt } from './costTimeline'

const plans = {
  doNothing: baseline as unknown as ScenarioDetail,
  quickFix: greedy as unknown as ScenarioDetail,
  trace: compound as unknown as ScenarioDetail,
}

describe('cost over the day', () => {
  it("each line ends at the engine's objective for that plan", () => {
    const points = costTimeline(plans, 500)
    expect(endsAt(points)).toEqual({ doNothing: 3300, quickFix: 1660, trace: 65 })
  })

  it('action costs count at the decision time; late and missed deliveries when they happen', () => {
    const points = costTimeline(plans, 500)
    const at = (t: number) => points.find((p) => p.t === t)
    expect(at(470)).toEqual({ t: 470, doNothing: 0, quickFix: 0, trace: 0 }) // before the decision
    expect(at(500)).toEqual({ t: 500, doNothing: 0, quickFix: 160, trace: 65 }) // actions taken
    expect(at(740)?.doNothing).toBe(300) // SH-22 and SH-23 arrive 50 min late at 12:20
    expect(at(810)?.doNothing).toBe(3300) // SH-21 missed: counts at its 13:30 deadline
    expect(at(890)?.quickFix).toBe(1660) // SH-50 arrives late at 14:50
    expect(points.map((p) => p.t)).toEqual([...points.map((p) => p.t)].sort((a, b) => a - b))
  })

  it('works with only some plans', () => {
    expect(endsAt(costTimeline({ trace: plans.trace }, 500))).toEqual({ trace: 65 })
  })
})
