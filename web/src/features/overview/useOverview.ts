import { useQueries, useQuery } from '@tanstack/react-query'
import { getDemoScenario, getDemoStory, getDemoWorld, type DemoStory } from '@/api/client'
import type { ScenarioDetail } from '@/api/types'
import { indexWorld } from '@/features/guided/labels'
import type { PlanKey } from './costTimeline'
import { DEMO_INCIDENT } from './demo'

/**
 * The Overview's data: the demo world, the T-07 demo run (a real DETERMINISTIC engine run in
 * api mode, the labelled FIXTURE run in demo mode) and the details of its three plans.
 * Nothing is computed here that the engine did not compute; the screens only arrange it.
 */
export function useOverview() {
  const world = useQuery({
    queryKey: ['overview', 'world'],
    queryFn: ({ signal }) => getDemoWorld({ signal }),
    staleTime: Infinity,
    retry: false,
  })
  const story = useQuery({
    queryKey: ['overview', 'story'],
    queryFn: ({ signal }) => getDemoStory(DEMO_INCIDENT, { signal }),
    staleTime: Infinity,
    retry: false,
  })
  const plans = planIds(story.data)
  const details = useQueries({
    queries: plans.map(([, scenarioId]) => ({
      queryKey: ['overview', 'scenario', story.data?.runId, scenarioId],
      queryFn: ({ signal }: { signal: AbortSignal }) => getDemoScenario(story.data!.runId, scenarioId, { signal }),
      staleTime: Infinity,
      retry: false,
    })),
  })
  const byPlan: Partial<Record<PlanKey, ScenarioDetail>> = {}
  plans.forEach(([key], i) => {
    const data = details[i]?.data
    if (data) byPlan[key] = data
  })
  return {
    world,
    index: world.data ? indexWorld(world.data) : undefined,
    story,
    details: byPlan,
    detailsPending: details.some((d) => d.isPending),
    detailsError: details.find((d) => d.isError)?.error ?? null,
    retryDetails: () => details.forEach((d) => d.isError && void d.refetch()),
  }
}

/** The three plans the Overview compares: do nothing, the quick (greedy) fix, TRACE's pick. */
function planIds(story: DemoStory | null | undefined): [PlanKey, string][] {
  if (!story) return []
  const out: [PlanKey, string][] = [['doNothing', story.baseline.scenario_id]]
  if (story.greedy) out.push(['quickFix', story.greedy.scenario_id])
  out.push(['trace', story.recommended.scenario_id])
  return out
}

/** Plain names of the three plans, used on every screen. */
export const PLAN_NAME: Record<PlanKey, string> = {
  doNothing: 'Do nothing',
  quickFix: 'Quick fix',
  trace: 'TRACE plan',
}
