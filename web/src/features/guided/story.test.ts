import { describe, expect, it } from 'vitest'
import type { RunView, ScenarioDetail, ScenarioSummary, World } from '@/api/types'
import compound from '@/mocks/fixtures/scenario_detail_compound.json'
import runView from '@/mocks/fixtures/run_view_completed.json'
import seedWorld from '@/mocks/local/world_demo_mini.json'
import { indexWorld } from './labels'
import { cardLine, checkedIdeas, fixCards, impactOf, proposer, rejections, tradeOff, waitingSentences, whySentences } from './story'

const w = indexWorld(seedWorld as unknown as World)
const fixture = () => structuredClone(runView) as unknown as RunView
const scenario = (run: RunView, id: string) => run.candidates.find((s) => s.scenario_id === id)!

describe('fixCards', () => {
  it('gives Do nothing, Quick fix and TRACE\'s fix, with the engine\'s recommendation marked', () => {
    const run = fixture()
    const cards = fixCards(run)
    expect(cards.map((c) => [c.role, c.title, c.scenario.scenario_id, c.recommended])).toEqual([
      ['nothing', 'Do nothing', 'sc-01', false],
      ['quick', 'Quick fix', 'sc-02', false],
      ['trace', "TRACE's fix", 'sc-03', true],
    ])
    const impact = impactOf(run.baseline!)
    expect(cardLine(cards[1]!, run, impact)).toBe('Saves €1,640 compared with doing nothing.')
    expect(cardLine(cards[2]!, run, impact)).toBe('Saves €3,235 compared with doing nothing.')
  })

  it('never offers a rejected plan as a fix', () => {
    const cards = fixCards(fixture())
    expect(cards.some((c) => c.scenario.feasible === false)).toBe(false)
  })

  it('says "Wait for the repair", positively, when the engine recommends doing nothing', () => {
    const run = fixture()
    run.recommendation = { ...run.recommendation!, scenario_id: run.baseline!.scenario_id }
    const cards = fixCards(run)
    expect(cards[0]).toMatchObject({ title: 'Wait for the repair', recommended: true })
    expect(cards.filter((c) => c.recommended)).toHaveLength(1)
    expect(cardLine(cards[0]!, run, impactOf(run.baseline!))).toBe(
      'TRACE recommends waiting: every fix costs more than the delay.',
    )
  })

  it('says nothing is affected when doing nothing costs nothing', () => {
    const run = fixture()
    const calm = { ...run.baseline!.metrics, objective_eur: 0, penalty_eur: 0, late: 0, unfulfilled: 0, critical_breaches: 0 }
    run.baseline = { ...run.baseline!, metrics: calm }
    run.candidates = []
    run.recommendation = { ...run.recommendation!, scenario_id: run.baseline.scenario_id }
    const impact = impactOf(run.baseline)
    expect(impact.none).toBe(true)
    expect(fixCards(run)).toHaveLength(1)
    expect(cardLine(fixCards(run)[0]!, run, impact)).toBe('Nothing is affected: TRACE recommends no change.')
  })

  it('shows one card when the search found the same plan as the quick fix', () => {
    // As on the live engine for T-09: "Greedy: T-03 runs L-30" and "Search: T-03 runs L-30", both €40.
    const run = fixture()
    const quick = scenario(run, 'sc-02')
    run.candidates = run.candidates.map((s) =>
      s.scenario_id === 'sc-03' ? { ...s, label: 'Search: T-02 replaces T-07 on L-12', metrics: { ...quick.metrics } } : s,
    )
    const cards = fixCards(run)
    expect(cards.map((c) => c.role)).toEqual(['nothing', 'quick'])
    // The engine recommended the search plan (sc-03); the merged card carries the badge.
    expect(cards[1]).toMatchObject({ scenario: { scenario_id: 'sc-02' }, recommended: true, sameAsSearch: true })
  })

  it('keeps two cards when the plans differ', () => {
    const cards = fixCards(fixture())
    expect(cards.find((c) => c.role === 'quick')!.sameAsSearch).toBeUndefined()
  })

  it('marks the quick fix when the engine recommends the greedy plan', () => {
    const run = fixture()
    run.recommendation = { ...run.recommendation!, scenario_id: 'sc-02' }
    const cards = fixCards(run)
    expect(cards.find((c) => c.role === 'quick')!.recommended).toBe(true)
    expect(cards.find((c) => c.role === 'trace')!.recommended).toBe(false)
  })
})

describe('checkedIdeas', () => {
  /** The fixture run plus a workable AI plan that loses on cost (test data only). */
  const withLosingAiPlan = (eur = 1200) => {
    const run = fixture()
    const ai: ScenarioSummary = {
      ...scenario(run, 'sc-04'),
      scenario_id: 'sc-05',
      label: 'LLM: T-02 runs L-12, hold L-30 25 min',
      feasible: true,
      rejection_reason: null,
      rank: 3,
      metrics: { ...scenario(run, 'sc-02').metrics, objective_eur: eur },
    }
    run.candidates = [...run.candidates, ai]
    return run
  }

  it('shows a workable AI plan that loses, compared with the recommendation', () => {
    const run = withLosingAiPlan()
    expect(checkedIdeas(run, fixCards(run))).toEqual([
      expect.objectContaining({
        scenario: expect.objectContaining({ scenario_id: 'sc-05' }),
        who: 'The AI',
        verdict: "The engine checked it: it works, but costs €1,200, €1,135 more than TRACE's fix.",
      }),
    ])
  })

  it('compares with waiting when waiting is recommended', () => {
    const run = withLosingAiPlan(4000)
    run.recommendation = { ...run.recommendation!, scenario_id: run.baseline!.scenario_id }
    const ideas = checkedIdeas(run, fixCards(run))
    expect(ideas.find((i) => i.scenario.scenario_id === 'sc-05')!.verdict).toBe(
      'The engine checked it: it works, but costs €4,000, €700 more than waiting.',
    )
  })

  it('leaves out the cards, the recommendation and refused plans', () => {
    const run = fixture()
    expect(checkedIdeas(run, fixCards(run))).toEqual([])
  })

  it('leaves out a plan that repeats a card (same plan, same cost)', () => {
    const run = fixture()
    const quick = scenario(run, 'sc-02')
    run.candidates = [...run.candidates, { ...quick, scenario_id: 'sc-06', source: 'LLM', label: 'LLM: T-02 replaces T-07 on L-12' }]
    expect(checkedIdeas(run, fixCards(run))).toEqual([])
  })
})

describe('rejections', () => {
  it('explains the AI plan the engine refused, in words, with the ids it names', () => {
    const [r, ...rest] = rejections(fixture())
    expect(rest).toHaveLength(0)
    expect(r).toMatchObject({
      who: 'The AI',
      because: 'a cold shipment can only travel in a refrigerated truck',
      code: 'REEFER_REQUIRED',
      engineText: 'SH-21 requires a reefer; T-05 is DRY.',
      entityIds: ['SH-21', 'T-05'],
    })
  })

  it('works for any refused candidate, e.g. a recorded REPLAY proposal with an unknown code', () => {
    const run = fixture()
    const replay: ScenarioSummary = {
      ...scenario(run, 'sc-04'),
      scenario_id: 'sc-09',
      source: 'REPLAY' as ScenarioSummary['source'],
      origin: 'ENGINE',
      rejection_reason: 'NEW_RULE: L-30 cannot wait at East Clinic.',
    }
    run.candidates = [replay]
    expect(rejections(run)).toEqual([
      expect.objectContaining({
        who: 'The replay proposal',
        because: 'L-30 cannot wait at East Clinic.',
        code: 'NEW_RULE',
        entityIds: ['L-30'],
      }),
    ])
  })

  it('names who proposed a plan', () => {
    expect(proposer('LLM')).toBe('The AI')
    expect(proposer('GREEDY')).toBe('The quick-fix rule')
    expect(proposer('RECORDED_REPLAY')).toBe('The recorded replay proposal')
  })
})

describe('whySentences', () => {
  it('builds at most three sentences from the engine result of the recommended plan', () => {
    const run = fixture()
    const detail = compound as unknown as ScenarioDetail
    const why = whySentences(scenario(run, 'sc-03'), detail, run.baseline, w)
    // Values from scenario_detail_compound.json: SH-21 at 13:15 (due 13:30) and SH-50 at 13:40
    // (due 14:00) both on time; SH-21 ready at 11:30; L-30 now leaves at 11:45; €65 vs €3,300.
    expect(why).toEqual([
      'Both critical shipments arrive before their deadlines.',
      'Shipment SH-21 (cold, critical, for East Clinic) is ready to change trucks at 11:30, in time for route L-30 (South Hub → East Clinic), which now leaves at 11:45.',
      'It costs €65 instead of €3,300 if nothing is done.',
    ])
  })

  it('says a connecting route leaves on time when its departure did not change', () => {
    const run = fixture()
    const detail = structuredClone(compound) as unknown as ScenarioDetail
    detail.result.leg_timings = detail.result.leg_timings.map((t) => (t.leg_id === 'L-30' ? { ...t, dep: t.planned_dep } : t))
    expect(whySentences(scenario(run, 'sc-03'), detail, run.baseline, w)[1]).toMatch(/route L-30 \(South Hub → East Clinic\), which leaves on time at 11:30\.$/)
  })

  it('leaves out what the result does not say', () => {
    const run = fixture()
    expect(whySentences(scenario(run, 'sc-03'), undefined, run.baseline, w)).toEqual([
      'It costs €65 instead of €3,300 if nothing is done.',
    ])
  })
})

describe('waitingSentences', () => {
  /** Shaped like the live T-02 run: waiting €1,500; fixes €2,060 and €1,660. */
  const waitingRun = () => {
    const run = fixture()
    run.baseline = { ...run.baseline!, metrics: { ...run.baseline!.metrics, objective_eur: 1500 } }
    const cost: Record<string, number> = { 'sc-02': 2060, 'sc-03': 1660 }
    run.candidates = run.candidates.map((s) =>
      s.scenario_id in cost ? { ...s, metrics: { ...s.metrics, objective_eur: cost[s.scenario_id]! } } : s,
    )
    run.recommendation = { ...run.recommendation!, scenario_id: run.baseline.scenario_id }
    return run
  }
  const detailWith = (outcomes: Partial<ScenarioDetail['result']['shipment_outcomes'][number]>[]) => {
    const d = structuredClone(compound) as unknown as ScenarioDetail
    d.result.shipment_outcomes = d.result.shipment_outcomes.map((o) => ({ ...o, ...outcomes.find((x) => x.shipment_id === o.shipment_id) }))
    return d
  }

  it('says why waiting wins: the cheapest fix costs more, and what the wait costs the shipments', () => {
    const detail = detailWith([
      { shipment_id: 'SH-21', status: 'UNFULFILLED', delivered_at: null, late_min: 0 },
      { shipment_id: 'SH-50', status: 'DELIVERED_LATE', delivered_at: 890, late_min: 50 },
    ])
    expect(waitingSentences(waitingRun(), detail, w)).toEqual([
      'The cheapest fix costs €1,660, more than the €1,500 that waiting costs.',
      'Shipment SH-21 (cold, critical, for East Clinic) is not delivered.',
      'Shipment SH-50 (cold, critical, for East Clinic) still arrives, 50 min late.',
    ])
  })

  it('says there is nothing to fix when nothing is affected', () => {
    const run = waitingRun()
    run.baseline = { ...run.baseline!, metrics: { ...run.baseline!.metrics, objective_eur: 0, late: 0, unfulfilled: 0, critical_breaches: 0 } }
    expect(waitingSentences(run, undefined, w)).toEqual([
      'No shipment is late or missed if nothing is done, so there is nothing to fix.',
    ])
  })

  it('makes no cost claim the numbers do not support', () => {
    const run = waitingRun()
    run.candidates = run.candidates.map((s) => ({ ...s, metrics: { ...s.metrics, objective_eur: 65 } }))
    expect(waitingSentences(run, undefined, w)).toEqual([])
  })

  it('says when no fix works at all', () => {
    const run = waitingRun()
    run.candidates = run.candidates.map((s) => ({ ...s, feasible: false }))
    expect(waitingSentences(run, undefined, w)).toEqual(['None of the fixes TRACE tested works without breaking a rule.'])
  })
})

describe('tradeOff', () => {
  it('names what a plan leaves broken, or says every shipment is on time', () => {
    const run = fixture()
    const m = run.baseline!.metrics
    expect(tradeOff(scenario(run, 'sc-03').metrics)).toBe('Every shipment arrives on time.')
    expect(tradeOff({ ...m, unfulfilled: 1, late: 0, critical_breaches: 1 })).toBe('1 shipment is not delivered, including 1 critical.')
    expect(tradeOff({ ...m, unfulfilled: 0, late: 2, critical_breaches: 0 })).toBe('2 shipments arrive late.')
    expect(tradeOff({ ...m, unfulfilled: 1, late: 1, critical_breaches: 0 })).toBe('1 shipment is not delivered and 1 shipment arrives late.')
  })
})
