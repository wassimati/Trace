import { ApiRequestError, getScenario } from '@/api/client'
import type { Action, Recommendation, RunView, ScenarioSummary } from '@/api/types'
import { formatEur } from '@/features/trace/eventDisplay'
import type { Status } from '@/ui/status-label'

/** A plan action in plain words, e.g. "Transfer SH-21 from L-12 to L-14". */
export function describeAction(action: Action): string {
  switch (action.type) {
    case 'TRANSFER_SHIPMENT':
      return `Transfer ${action.shipment_id} from ${action.from_leg} to ${action.to_leg}`
    case 'HOLD_DEPARTURE':
      return `Hold ${action.leg_id} for ${action.minutes} min`
    case 'REASSIGN_LEGS':
      return `Reassign ${action.leg_ids.join(', ')} to ${action.vehicle_id} with driver ${action.driver_id}`
    case 'NO_ACTION':
      return 'No action'
  }
}

/**
 * Lab column order: the no-action baseline first (the reference), then feasible candidates by
 * the engine's rank, then infeasible ones. Ties keep the API order.
 */
export function orderScenarios(run: RunView | undefined): ScenarioSummary[] {
  if (!run) return []
  const weight = (s: ScenarioSummary) => (!s.feasible ? Infinity : (s.rank ?? Number.MAX_SAFE_INTEGER))
  const candidates = [...(run.candidates ?? [])].sort((a, b) => weight(a) - weight(b))
  return [...(run.baseline ? [run.baseline] : []), ...candidates]
}

/** The selected scenario, else the recommended one, else the first column. */
export function resolveSelected(
  scenarios: ScenarioSummary[],
  selectedId: string | null,
  recommendation: Recommendation | null | undefined,
): ScenarioSummary | undefined {
  return (
    scenarios.find((s) => s.scenario_id === selectedId) ??
    scenarios.find((s) => s.scenario_id === recommendation?.scenario_id) ??
    scenarios[0]
  )
}

export type VerdictKind = 'recommended' | 'baseline' | 'ranked-lower' | 'feasible' | 'infeasible'

export const VERDICT_STATUS: Record<VerdictKind, Status> = {
  recommended: 'recovered',
  infeasible: 'disrupted',
  baseline: 'neutral',
  'ranked-lower': 'neutral',
  feasible: 'neutral',
}

export interface Verdict {
  kind: VerdictKind
  label: string
  /** "Rank 2 of 3" for ranked feasible plans. */
  rank?: string
}

/** Feasible plans the engine ranked (infeasible plans are never ranked). */
export function rankedCount(scenarios: ScenarioSummary[]): number {
  return scenarios.filter((s) => s.feasible && s.rank != null).length
}

export function verdict(s: ScenarioSummary, recommendation: Recommendation | null | undefined, ranked: number): Verdict {
  if (!s.feasible) return { kind: 'infeasible', label: 'Infeasible' }
  const rank = s.rank != null ? `Rank ${s.rank} of ${ranked}` : undefined
  if (recommendation?.scenario_id === s.scenario_id) return { kind: 'recommended', label: 'Recommended', rank }
  if (s.source === 'NO_ACTION') return { kind: 'baseline', label: 'Baseline', rank }
  if (s.rank != null) return { kind: 'ranked-lower', label: 'Feasible · ranked lower', rank }
  return { kind: 'feasible', label: 'Feasible', rank }
}

/**
 * Cost difference against the no-action baseline, from the API's objective_eur values:
 * "saves €3,235 vs no action". Never for infeasible plans or for the baseline itself.
 */
export function costVsNoAction(s: ScenarioSummary, baseline: ScenarioSummary | null | undefined): string | undefined {
  if (!s.feasible || !baseline?.feasible || s.scenario_id === baseline.scenario_id) return undefined
  const diff = baseline.metrics.objective_eur - s.metrics.objective_eur
  if (diff > 0) return `saves ${formatEur(diff)} vs no action`
  if (diff < 0) return `costs ${formatEur(-diff)} more vs no action`
  return 'same cost as no action'
}

/** Errors meaning "this backend or fixture set has no details for that scenario". */
export function isUnavailable(error: unknown): boolean {
  return error instanceof ApiRequestError && (error.code === 'NOT_FOUND' || error.code === 'NOT_IMPLEMENTED')
}

export function describeRunError(error: unknown): { title: string; message: string; code?: string } {
  if (!(error instanceof ApiRequestError)) {
    return { title: 'Could not load scenarios', message: 'An unexpected error occurred.' }
  }
  const code = error.code
  switch (code) {
    case 'NETWORK_ERROR':
      return { title: 'Backend unreachable', message: 'Could not reach the server to load the scenarios.', code }
    case 'NOT_FOUND':
      return { title: 'Run not found', message: 'This run does not exist in your session.', code }
    case 'NOT_IMPLEMENTED':
      return { title: 'Scenarios are not available yet', message: 'This backend does not serve run results yet.', code }
    default:
      return { title: 'Could not load scenarios', message: error.message, code }
  }
}

/** Query options for one scenario's details, shared by the Lab and the proof card (same cache). */
export function scenarioDetailQuery(runId: string, scenarioId: string) {
  return {
    queryKey: ['scenario', runId, scenarioId],
    queryFn: () => getScenario(runId, scenarioId),
    retry: false,
    staleTime: Infinity,
  } as const
}
