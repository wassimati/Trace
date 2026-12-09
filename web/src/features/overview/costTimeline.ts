import type { ScenarioDetail } from '@/api/types'

/**
 * "Disruption cost over the day", built in the browser from each plan's engine results (the
 * API has no time series). A plan's action cost counts from the decision time; a late delivery
 * counts when it arrives; a missed delivery counts at its deadline. The last point of each line
 * equals the engine's objective for that plan, which the caller can check (see `endsAt`).
 */
export type PlanKey = 'doNothing' | 'quickFix' | 'trace'

export interface CostPoint {
  /** Minutes from 00:00 of the operating day. */
  t: number
  doNothing?: number
  quickFix?: number
  trace?: number
}

/** Cost changes of one plan: [minute, euros added]. */
function changes(detail: ScenarioDetail, decisionTime: number): [number, number][] {
  const out: [number, number][] = []
  const actions = detail.result.metrics.action_cost_eur
  if (actions > 0) out.push([decisionTime, actions])
  for (const s of detail.result.shipment_outcomes) {
    if (s.penalty_eur <= 0) continue
    const when = s.delivered_at ?? s.deadline // missed: it counts once the deadline has passed
    out.push([when, s.penalty_eur])
  }
  return out
}

/**
 * One row per minute where any plan's cost changes, plus the start and end of the window,
 * with each plan's running total (a step line).
 */
export function costTimeline(
  plans: Partial<Record<PlanKey, ScenarioDetail>>,
  decisionTime: number,
  padMin = 30,
): CostPoint[] {
  const perPlan = (Object.entries(plans) as [PlanKey, ScenarioDetail | undefined][])
    .filter((e): e is [PlanKey, ScenarioDetail] => e[1] !== undefined)
    .map(([key, d]) => [key, changes(d, decisionTime)] as const)
  const times = new Set<number>([decisionTime - padMin, decisionTime])
  for (const [, cs] of perPlan) for (const [t] of cs) times.add(t)
  const last = Math.max(...times)
  times.add(last + padMin)
  return [...times]
    .sort((a, b) => a - b)
    .map((t) => {
      const row: CostPoint = { t }
      for (const [key, cs] of perPlan) row[key] = cs.filter(([at]) => at <= t).reduce((sum, [, eur]) => sum + eur, 0)
      return row
    })
}

/** Each plan's value at the end of the window (should equal its engine objective). */
export function endsAt(points: CostPoint[]): Partial<Record<PlanKey, number>> {
  const lastRow = points[points.length - 1]
  if (!lastRow) return {}
  const values: Partial<Record<PlanKey, number>> = {}
  for (const key of ['doNothing', 'quickFix', 'trace'] as const) if (lastRow[key] !== undefined) values[key] = lastRow[key]
  return values
}
