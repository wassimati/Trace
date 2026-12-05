/**
 * Quick fix vs TRACE: which two futures to put side by side, and what each one leads to.
 * Pure functions over engine summaries: every number shown comes from ScenarioMetrics.
 */
import type { ScenarioSummary } from '@/api/types'

export type LeftKind = 'quick-fix' | 'no-action'

export interface Comparison {
  /** The obvious move: the greedy plan, or doing nothing when greedy is not a distinct option. */
  left: ScenarioSummary
  leftKind: LeftKind
  /** TRACE's recommendation (best evaluated feasible plan). */
  right: ScenarioSummary
}

/**
 * Right = the recommended scenario. Left = the feasible greedy plan if it is a different
 * plan, otherwise "no action". Null when there is nothing honest to compare.
 */
export function pickComparison(
  scenarios: readonly ScenarioSummary[],
  recommendedId: string | null | undefined,
): Comparison | null {
  const right = scenarios.find((s) => s.scenario_id === recommendedId && s.feasible)
  if (!right) return null
  const greedy = scenarios.find((s) => s.source === 'GREEDY' && s.feasible && s.scenario_id !== right.scenario_id)
  if (greedy) return { left: greedy, leftKind: 'quick-fix', right }
  const none = scenarios.find((s) => s.source === 'NO_ACTION' && s.scenario_id !== right.scenario_id)
  return none ? { left: none, leftKind: 'no-action', right } : null
}

export type VerdictTone = 'danger' | 'warning' | 'success'

export interface VerdictItem {
  text: string
  tone: VerdictTone
}

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`

/** What a plan leads to, worst first. Zero counts are left out. */
export function verdict(metrics: ScenarioSummary['metrics']): VerdictItem[] {
  const items: VerdictItem[] = []
  const unfulfilled = metrics.unfulfilled ?? 0
  const late = metrics.late ?? 0
  const critical = metrics.critical_breaches ?? 0
  if (critical > 0) items.push({ text: plural(critical, 'critical delivery broken', 'critical deliveries broken'), tone: 'danger' })
  if (unfulfilled > 0) items.push({ text: `${plural(unfulfilled, 'shipment', 'shipments')} not delivered`, tone: 'danger' })
  if (late > 0) items.push({ text: `${plural(late, 'shipment', 'shipments')} late`, tone: 'warning' })
  if (items.length === 0) items.push({ text: 'Nothing late or missed', tone: 'success' })
  return items
}
