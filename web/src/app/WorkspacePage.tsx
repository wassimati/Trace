import { FileCheck2, FlaskConical, ListTree, Network, PanelRight } from 'lucide-react'
import { useState } from 'react'
import { useParams } from 'react-router'
import { ProofCard } from '@/features/decision/ProofCard'
import { Clarification } from '@/features/incident/Clarification'
import { ScenarioLab } from '@/features/scenarios/ScenarioLab'
import { RunTrace } from '@/features/trace/RunTrace'
import { Panel } from '@/ui/panel'
import { EmptyState } from '@/ui/states'
import { useDocumentTitle } from '@/ui/useDocumentTitle'

const LAB_ID = 'scenario-lab'

function showScenarioLab() {
  const lab = document.getElementById(LAB_ID)
  lab?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
  lab?.focus({ preventScroll: true })
}

/**
 * Impact workspace layout (Team Playbook p.8): Trace left, Network centre, Inspector right,
 * Scenario Lab and proof card across the bottom. Trace FE-04 and Scenario Lab FE-05 (Aya 1); Network and
 * Inspector (Aya 2). The selected scenario is local to this page until the shared workspace
 * store (Aya 2, VIS-02) exists.
 */
export function WorkspacePage() {
  const { runId } = useParams()
  const [selection, setSelection] = useState<{ runId: string; scenarioId: string } | null>(null)
  const selectedId = runId && selection?.runId === runId ? selection.scenarioId : null
  useDocumentTitle(runId ? `Run ${runId}` : 'Workspace')

  return (
    <div className="flex min-h-full flex-col gap-3 p-3">
      <h1 className="sr-only">{runId ? `Workspace for run ${runId}` : 'Workspace'}</h1>
      {runId && (
        <div className="flex h-9 shrink-0 items-center gap-2 rounded-md border bg-card px-3 text-sm">
          <span className="text-muted-foreground">Run</span>
          <span className="font-mono" data-testid="run-id">
            {runId}
          </span>
        </div>
      )}

      {runId && <Clarification key={runId} runId={runId} />}

      <div className="grid h-[min(640px,70vh)] min-h-[480px] shrink-0 grid-cols-[minmax(260px,320px)_minmax(0,1fr)_minmax(280px,340px)] gap-3">
        <Panel title="Trace">
          {runId ? (
            <RunTrace key={runId} runId={runId} onCompare={showScenarioLab} />
          ) : (
            <EmptyState icon={ListTree} title="No run yet" description="Run events will appear here once a run starts." />
          )}
        </Panel>

        <Panel title="Network">
          <EmptyState
            icon={Network}
            title="No incident loaded"
            description="The dependency graph will appear here."
            className="h-full"
          />
        </Panel>

        <Panel title="Inspector">
          <EmptyState icon={PanelRight} title="Nothing selected" description="Select a node to inspect it." />
        </Panel>
      </div>

      <div className="grid shrink-0 grid-cols-[minmax(0,1fr)_minmax(300px,380px)] items-start gap-3">
        <Panel id={LAB_ID} title="Scenario Lab" className="focus-visible:outline-none">
          {runId ? (
            <ScenarioLab
              key={runId}
              runId={runId}
              selectedId={selectedId}
              onSelect={(scenarioId) => setSelection({ runId, scenarioId })}
            />
          ) : (
            <EmptyState
              icon={FlaskConical}
              title="No scenarios evaluated"
              description="Recovery plans evaluated by the engine will be compared here."
            />
          )}
        </Panel>
        <Panel title="Proof card">
          {runId ? (
            <ProofCard key={runId} runId={runId} selectedId={selectedId} />
          ) : (
            <EmptyState icon={FileCheck2} title="No proof card yet" description="The recommended plan and its evidence appear here." />
          )}
        </Panel>
      </div>
    </div>
  )
}
