import { useQuery } from '@tanstack/react-query'
import type { RunView } from '@/api/types'
import { scenarioDetailQuery } from '@/features/scenarios/scenarioDisplay'
import { labelIdsIn, type WorldIndex } from './labels'
import { impactOf, planLabel, planSentence } from './story'

/**
 * The engine's recommended scenario for a finished run, and its plan in one plain sentence.
 * Shared by the short answer (step 1) and the recommendation (step 4), so both always agree.
 * "waiting" means the engine recommends doing nothing (every fix costs more than the delay).
 */
export function useRecommendedPlan(runId: string, run: RunView, world: WorldIndex | undefined) {
  const baseline = run.baseline!
  const recommended =
    run.candidates.find((s) => s.scenario_id === run.recommendation?.scenario_id) ??
    (run.recommendation?.scenario_id === baseline.scenario_id ? baseline : undefined)
  const detail = useQuery({ ...scenarioDetailQuery(runId, recommended?.scenario_id ?? ''), enabled: recommended !== undefined })
  const waiting = recommended?.scenario_id === baseline.scenario_id
  const plan = !recommended
    ? undefined
    : waiting
      ? impactOf(baseline).none
        ? 'Nothing is affected, so no change is needed.'
        : 'Wait for the repair: every fix costs more than the delay.'
      : (planSentence(detail.data?.plan?.actions, world) ?? `${labelIdsIn(planLabel(recommended), world)}.`)
  return { recommended, detail, waiting, plan }
}
