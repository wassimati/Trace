/**
 * The guided view's reading of a run: impact, the three fix cards, rejected plans, and the
 * "why" sentences. Pure functions over the run view, scenario details and world: every number
 * and time comes from the engine's results (or labelled fixtures); only the wording is ours.
 */
import type { Action, RunView, ScenarioDetail, ScenarioMetrics, ScenarioSummary } from '@/api/types'
import { formatEur, splitReason } from '@/features/trace/eventDisplay'
import { formatSimTime } from '@/features/overview/demo'
import { inSentence, type WorldIndex } from './labels'

// ---------------------------------------------------------------------------------- impact

export interface Impact {
  late: number
  notDelivered: number
  criticalBreaches: number
  costEur: number
  /** Nothing is late or lost and doing nothing costs nothing. */
  none: boolean
}

export function impactOf(baseline: ScenarioSummary): Impact {
  const m = baseline.metrics
  return {
    late: m.late,
    notDelivered: m.unfulfilled,
    criticalBreaches: m.critical_breaches,
    costEur: m.objective_eur,
    none: m.late === 0 && m.unfulfilled === 0 && m.objective_eur === 0,
  }
}

/** Shipments hurt when nothing is done, worst first, from the no-action scenario's details. */
export function affectedShipments(detail: ScenarioDetail | null | undefined) {
  const rank = { UNFULFILLED: 0, DELIVERED_LATE: 1, DELIVERED_ON_TIME: 2 } as const
  return (detail?.result.shipment_outcomes ?? [])
    .filter((o) => o.status !== 'DELIVERED_ON_TIME')
    .sort((a, b) => rank[a.status] - rank[b.status] || a.shipment_id.localeCompare(b.shipment_id))
}

// ---------------------------------------------------------------------------------- actions

/** One action in plain words, with every id labelled. */
export function plainAction(action: Action, w: WorldIndex | undefined): string {
  switch (action.type) {
    case 'TRANSFER_SHIPMENT':
      return `Move ${inSentence(action.shipment_id, w)} onto ${inSentence(action.to_leg, w)}`
    case 'HOLD_DEPARTURE':
      return `Hold ${inSentence(action.leg_id, w)} for ${action.minutes} min`
    case 'REASSIGN_LEGS':
      return `Give ${action.leg_ids.map((id) => inSentence(id, w)).join(' and ')} to ${inSentence(action.vehicle_id, w)}`
    case 'NO_ACTION':
      return 'Change nothing and wait for the repair'
  }
}

/** A whole plan as one sentence: "Move …, hold … and give …." */
export function planSentence(actions: readonly Action[] | undefined, w: WorldIndex | undefined): string | undefined {
  if (!actions?.length) return undefined
  const parts = actions.map((a, i) => {
    const text = plainAction(a, w)
    return i === 0 ? text : text.charAt(0).toLowerCase() + text.slice(1)
  })
  const sentence = parts.length === 1 ? parts[0]! : `${parts.slice(0, -1).join(', ')} and ${parts.at(-1)}`
  return `${sentence}.`
}

/** What a plan leaves broken, in words, from its metrics. */
export function tradeOff(m: ScenarioMetrics): string {
  if (m.unfulfilled === 0 && m.late === 0) return 'Every shipment arrives on time.'
  const parts = [
    m.unfulfilled ? `${m.unfulfilled} ${m.unfulfilled === 1 ? 'shipment is' : 'shipments are'} not delivered` : '',
    m.late ? `${m.late} ${m.late === 1 ? 'shipment arrives' : 'shipments arrive'} late` : '',
  ].filter(Boolean)
  const critical = m.critical_breaches ? `, including ${m.critical_breaches} critical` : ''
  return `${parts.join(' and ')}${critical}.`.replace(/^\w/, (c) => c.toUpperCase())
}

// ---------------------------------------------------------------------------------- fixes

export type FixRole = 'nothing' | 'quick' | 'trace'

export interface FixCard {
  role: FixRole
  title: string
  scenario: ScenarioSummary
  recommended: boolean
  /** The quick fix is also what TRACE's search found (same plan, same cost): one card, not two. */
  sameAsSearch?: boolean
}

/** A plan label without its source prefix: "Greedy: T-03 runs L-30" → "T-03 runs L-30". */
export const planLabel = (s: ScenarioSummary) => s.label.replace(/^[A-Za-z ]+:\s*/, '')

const samePlan = (a: ScenarioSummary, b: ScenarioSummary) =>
  planLabel(a) === planLabel(b) && a.metrics.objective_eur === b.metrics.objective_eur

/**
 * The three cards: Do nothing (the baseline), Quick fix (the best feasible greedy plan) and
 * TRACE's fix (the best feasible plan from search or the AI). Each card appears only if the run
 * has that scenario; "recommended" is the engine's recommendation, wherever it falls.
 */
export function fixCards(run: RunView | undefined): FixCard[] {
  if (!run?.baseline) return []
  const recommendedId = run.recommendation?.scenario_id
  const byRank = (a: ScenarioSummary, b: ScenarioSummary) => (a.rank ?? Infinity) - (b.rank ?? Infinity)
  const feasible = run.candidates.filter((s) => s.feasible).sort(byRank)
  const quick = feasible.find((s) => s.source === 'GREEDY')
  const trace =
    feasible.find((s) => s.scenario_id === recommendedId && s.source !== 'GREEDY') ??
    feasible.find((s) => s.source !== 'GREEDY' && s.source !== 'NO_ACTION')
  const waiting = recommendedId === run.baseline.scenario_id
  const cards: FixCard[] = [
    { role: 'nothing', title: waiting ? 'Wait for the repair' : 'Do nothing', scenario: run.baseline, recommended: waiting },
  ]
  const same = quick !== undefined && trace !== undefined && samePlan(quick, trace)
  if (quick) {
    const recommended = quick.scenario_id === recommendedId || (same && trace.scenario_id === recommendedId)
    cards.push({ role: 'quick', title: 'Quick fix', scenario: quick, recommended, sameAsSearch: same || undefined })
  }
  if (trace && !same) cards.push({ role: 'trace', title: "TRACE's fix", scenario: trace, recommended: trace.scenario_id === recommendedId })
  return cards
}

/** One line for a card, positive when waiting is the engine's recommendation. */
export function cardLine(card: FixCard, run: RunView, impact: Impact): string {
  if (card.role === 'nothing' && card.recommended) {
    return impact.none
      ? 'Nothing is affected: TRACE recommends no change.'
      : 'TRACE recommends waiting: every fix costs more than the delay.'
  }
  if (card.role === 'nothing') return 'Keep the plan as it is and wait for the repair.'
  const baseline = run.baseline!
  const diff = baseline.metrics.objective_eur - card.scenario.metrics.objective_eur
  if (diff > 0) return `Saves ${formatEur(diff)} compared with doing nothing.`
  if (diff < 0) return `Costs ${formatEur(-diff)} more than doing nothing.`
  return 'Costs the same as doing nothing.'
}

export interface CheckedIdea {
  scenario: ScenarioSummary
  /** "The AI" */
  who: string
  /** One line comparing it with the recommendation, from the engine's costs. */
  verdict: string
}

/**
 * Plans the engine checked and found workable but did not pick, that no card already shows:
 * typically an AI proposal that loses on cost. Shown so the comparison is visible: the AI
 * proposes, the engine validates and ranks.
 */
export function checkedIdeas(run: RunView | undefined, cards: readonly FixCard[]): CheckedIdea[] {
  if (!run?.baseline) return []
  const recommendedId = run.recommendation?.scenario_id
  const recommended =
    run.candidates.find((s) => s.scenario_id === recommendedId) ??
    (recommendedId === run.baseline.scenario_id ? run.baseline : undefined)
  const onCards = cards.map((c) => c.scenario)
  const byRank = (a: ScenarioSummary, b: ScenarioSummary) => (a.rank ?? Infinity) - (b.rank ?? Infinity)
  return run.candidates
    .filter((s) => s.feasible && s.scenario_id !== recommendedId && !onCards.some((c) => c.scenario_id === s.scenario_id || samePlan(c, s)))
    .sort(byRank)
    .map((s) => {
      const cost = formatEur(s.metrics.objective_eur)
      const versus = recommended?.scenario_id === run.baseline!.scenario_id ? 'waiting' : "TRACE's fix"
      const diff = recommended ? s.metrics.objective_eur - recommended.metrics.objective_eur : 0
      const verdict = !recommended
        ? `The engine checked it: it works and costs ${cost}.`
        : diff > 0
          ? `The engine checked it: it works, but costs ${cost}, ${formatEur(diff)} more than ${versus}.`
          : `The engine checked it: it works and costs ${cost}, but ${versus} ranks higher.`
      return { scenario: s, who: proposer(s.source), verdict }
    })
}

// ---------------------------------------------------------------------------------- rejected

/** Plain meaning of each engine violation code (backend/app/domain/results.py ViolationCode). */
const VIOLATION_PLAIN: Record<string, string> = {
  REEFER_REQUIRED: 'a cold shipment can only travel in a refrigerated truck',
  CAPACITY_EXCEEDED: 'the truck has no room for that cargo',
  VEHICLE_UNAVAILABLE: 'that truck is not available at that time',
  VEHICLE_OVERLAP: 'that truck would need to be on two routes at once',
  DRIVER_UNAVAILABLE: 'that driver is not available',
  DRIVER_OVERLAP: 'that driver would need to drive two routes at once',
  DRIVER_SHIFT_EXCEEDED: 'it would keep the driver past the end of their shift',
  LOCATION_MISMATCH: 'the truck or driver is not where the route starts',
  ROUTE_DISCONTINUITY: "the shipment's journey would no longer connect",
  HOLD_OUT_OF_BOUNDS: 'it holds a departure for longer than allowed',
  ALREADY_DEPARTED: 'it changes a route that has already left',
  UNKNOWN_ENTITY: 'it refers to something that is not in the network',
  CYCLE_DETECTED: 'it would create a loop in the schedule',
}

/** Who proposed a plan, in words. Unknown sources (e.g. a future REPLAY) keep their own name. */
export function proposer(source: string): string {
  switch (source) {
    case 'LLM':
      return 'The AI'
    case 'GREEDY':
      return 'The quick-fix rule'
    case 'SEARCH':
      return "TRACE's search"
    case 'NO_ACTION':
      return 'Doing nothing'
    default:
      return `The ${source.toLowerCase().replace(/_/g, ' ')} proposal`
  }
}

export interface Rejection {
  scenario: ScenarioSummary
  /** "The AI suggested" */
  who: string
  /** Plain meaning of the engine's reason ("a cold shipment can only travel in a refrigerated truck"). */
  because: string
  /** The engine's exact code and text, unchanged. */
  code?: string
  engineText?: string
  /** Ids the engine's reason names, in order (shown as labelled tags). */
  entityIds: string[]
}

/** Every infeasible candidate, whatever its source or origin (LLM, a recorded replay, …). */
export function rejections(run: RunView | undefined): Rejection[] {
  return (run?.candidates ?? [])
    .filter((s) => !s.feasible)
    .map((s) => {
      const reason = s.rejection_reason ? splitReason(s.rejection_reason) : undefined
      const plain = reason?.code ? VIOLATION_PLAIN[reason.code] : undefined
      return {
        scenario: s,
        who: proposer(s.source),
        because: plain ?? reason?.text ?? 'it breaks one of the network rules',
        code: reason?.code,
        engineText: reason?.text,
        entityIds: [...new Set(reason?.text.match(/\b(?:SH|T|L|D)-\d+\b/g) ?? [])],
      }
    })
}

// ---------------------------------------------------------------------------------- why

/**
 * Up to three short sentences on why the recommended plan works, from the engine's results:
 * the critical shipments' arrival against their deadline, the connection that is now made,
 * and the cost against doing nothing. Sentences whose data is missing are left out.
 */
export function whySentences(
  recommended: ScenarioSummary,
  detail: ScenarioDetail | null | undefined,
  baseline: ScenarioSummary | null | undefined,
  w: WorldIndex | undefined,
): string[] {
  const out: string[] = []
  const outcomes = detail?.result.shipment_outcomes ?? []
  const critical = outcomes.filter((o) => o.priority === 'CRITICAL')
  const onTime = critical.filter((o) => o.status === 'DELIVERED_ON_TIME' && o.delivered_at != null)
  if (critical.length > 0 && onTime.length === critical.length) {
    const first = onTime[0]!
    const margin = first.deadline - first.delivered_at!
    out.push(
      critical.length === 1
        ? `The critical ${inSentence(first.shipment_id, w)} arrives at ${formatSimTime(first.delivered_at!)}, ${margin} min before its ${formatSimTime(first.deadline)} deadline.`
        : `${critical.length === 2 ? 'Both' : `All ${critical.length}`} critical shipments arrive before their deadlines.`,
    )
  }
  const transfer = detail?.result.events.find((e) => e.type === 'TRANSFER_READY')
  if (transfer) {
    // The connecting route: the engine names it (detail.to_leg); older results do not, so fall
    // back to the shipment's last route in the world.
    const leg =
      typeof transfer.detail?.to_leg === 'string' ? transfer.detail.to_leg : w?.shipment(transfer.entity_id)?.leg_ids.at(-1)
    const timing = leg ? detail?.result.leg_timings.find((t) => t.leg_id === leg) : undefined
    const who = inSentence(transfer.entity_id, w).replace(/^\w/, (c) => c.toUpperCase())
    out.push(
      timing?.dep != null
        ? `${who} is ready to change trucks at ${formatSimTime(transfer.t)}, in time for ${inSentence(leg!, w)}, which ${
            timing.dep === timing.planned_dep ? 'leaves on time at' : 'now leaves at'
          } ${formatSimTime(timing.dep)}.`
        : `${who} is ready to change trucks at ${formatSimTime(transfer.t)}.`,
    )
  }
  if (baseline && baseline.scenario_id !== recommended.scenario_id) {
    out.push(
      `It costs ${formatEur(recommended.metrics.objective_eur)} instead of ${formatEur(baseline.metrics.objective_eur)} if nothing is done.`,
    )
  }
  return out.slice(0, 3)
}

/**
 * Why waiting is the recommendation, from the engine's results: nothing to fix, or every fix
 * costs more than the delay (the cheapest one named), and what the wait costs the shipments.
 */
export function waitingSentences(run: RunView, detail: ScenarioDetail | null | undefined, w: WorldIndex | undefined): string[] {
  const baseline = run.baseline!
  if (impactOf(baseline).none) return ['No shipment is late or missed if nothing is done, so there is nothing to fix.']
  const out: string[] = []
  const cheapest = run.candidates
    .filter((s) => s.feasible && s.scenario_id !== baseline.scenario_id)
    .sort((a, b) => a.metrics.objective_eur - b.metrics.objective_eur)[0]
  if (!cheapest) out.push('None of the fixes TRACE tested works without breaking a rule.')
  else if (cheapest.metrics.objective_eur > baseline.metrics.objective_eur) {
    out.push(
      `The cheapest fix costs ${formatEur(cheapest.metrics.objective_eur)}, more than the ${formatEur(baseline.metrics.objective_eur)} that waiting costs.`,
    )
  }
  for (const o of affectedShipments(detail).slice(0, 2)) {
    const who = cap(inSentence(o.shipment_id, w))
    out.push(o.status === 'UNFULFILLED' ? `${who} is not delivered.` : `${who} still arrives, ${o.late_min} min late.`)
  }
  return out.slice(0, 3)
}

const cap = (text: string) => text.charAt(0).toUpperCase() + text.slice(1)
