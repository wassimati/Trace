import { useQuery } from '@tanstack/react-query'
import { getRun, getWorldGraph } from '@/api/client'
import { orderScenarios, scenarioDetailQuery } from '@/features/scenarios/scenarioDisplay'
import { LoadingState } from '@/ui/states'
import { pickComparison } from './compare'
import { CompareFutures } from './CompareFutures'

/**
 * Quick fix vs TRACE for one run, ready to mount with just the run id. Uses the same query
 * keys as the workspace (run, scenario details, world graph), so it adds no extra requests
 * for data the page already loaded. Renders nothing until the run has a recommendation and
 * an honest alternative to compare it with.
 */
export function QuickFixVsTrace({ runId }: { runId: string }) {
  const run = useQuery({ queryKey: ['run', runId], queryFn: ({ signal }) => getRun(runId, { signal }), retry: false })
  const comparison = pickComparison(orderScenarios(run.data), run.data?.recommendation?.scenario_id)
  const left = useQuery({
    ...scenarioDetailQuery(runId, comparison?.left.scenario_id ?? ''),
    enabled: comparison !== null,
  })
  const right = useQuery({
    ...scenarioDetailQuery(runId, comparison?.right.scenario_id ?? ''),
    enabled: comparison !== null,
  })
  const graph = useQuery({ queryKey: ['world-graph'], queryFn: getWorldGraph, retry: false, staleTime: Infinity })

  if (!comparison) return null
  if (left.isError || right.isError || graph.isError) return null
  if (!left.data || !right.data || !graph.data) return <LoadingState label="Loading the two futures…" />
  return (
    <CompareFutures
      graph={graph.data}
      left={left.data}
      leftKind={comparison.leftKind}
      right={right.data}
      leftSummary={comparison.left}
      rightSummary={comparison.right}
    />
  )
}
