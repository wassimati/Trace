import { EvidenceTable } from '@/features/evidence/EvidenceTable'
import { CausalInspector } from '@/features/inspector/CausalInspector'
import { EventTimeline } from '@/features/timeline/EventTimeline'
import { useWorkspace } from '@/state/workspace'
import { DependencyGraph } from './DependencyGraph'
import { OriginBadge } from './OriginBadge'
import type { ScenarioDetail, WorldGraph } from './types'

export interface AnalysisWorkspaceProps {
  graph: WorldGraph
  /** Scenario details of the run; the active one is chosen by workspace.activeScenarioId. */
  scenarios: readonly ScenarioDetail[]
}

/**
 * Aya 2's part of the incident workspace: graph (centre), inspector (right), replay and
 * evidence (below). Aya 1 mounts it next to the run trace and Scenario Lab, which sets
 * `activeScenarioId` through `useWorkspace().selectScenario`.
 */
export function AnalysisWorkspace({ graph, scenarios }: AnalysisWorkspaceProps) {
  const activeScenarioId = useWorkspace((s) => s.activeScenarioId)
  const scenario = scenarios.find((s) => s.summary.scenario_id === activeScenarioId) ?? null

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <span className="text-muted-foreground">Showing:</span>
        <span className="font-medium" data-testid="active-scenario">
          {scenario ? scenario.summary.label : 'Base world (no scenario selected)'}
        </span>
        {scenario && <OriginBadge origin={scenario.result.origin} />}
      </div>
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_340px]">
        <DependencyGraph graph={graph} scenario={scenario} />
        <CausalInspector graph={graph} scenario={scenario} />
      </div>
      <EventTimeline scenario={scenario} />
      <EvidenceTable scenario={scenario} />
    </div>
  )
}
