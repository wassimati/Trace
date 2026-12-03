import { ArrowRight, FileCheck2, FlaskConical, ListTree, Network, PanelRight, Truck } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { ProofCard } from '@/features/decision/ProofCard'
import { Clarification } from '@/features/incident/Clarification'
import { DEMO_STATE } from '@/features/overview/demo'
import { ScenarioLab } from '@/features/scenarios/ScenarioLab'
import { RunTrace } from '@/features/trace/RunTrace'
import { Panel } from '@/ui/panel'
import { Button } from '@/ui/primitives/button'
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
 * Scenario Lab and proof card across the bottom. Trace FE-04 and Scenario Lab FE-05 (Aya 1);
 * Network and Inspector (Aya 2). The selected scenario is local to this page until the shared
 * workspace store (Aya 2, VIS-02) exists. Without a run, one message replaces the panels.
 */
export function WorkspacePage() {
  const { runId } = useParams()
  useDocumentTitle(runId ? `Run ${runId}` : 'Workspace')
  return runId ? <RunWorkspace runId={runId} /> : <NoRun />
}

function NoRun() {
  return (
    <div className="mx-auto flex min-h-full max-w-xl items-center px-6 py-10">
      <section
        aria-labelledby="no-run-h"
        className="w-full overflow-hidden rounded-md border border-border-strong bg-card"
      >
        <div className="flex items-center gap-2 border-b border-border-strong bg-panel-header px-5 py-2 text-xs font-semibold tracking-wider uppercase">
          <Truck className="size-4 text-muted-foreground" aria-hidden /> Workspace
        </div>
        <div className="space-y-4 p-6">
          <h1 id="no-run-h" className="text-2xl font-semibold tracking-tight">
            No run open
          </h1>
          <p className="text-muted-foreground">
            The workspace shows one run: its trace, the network impact, the compared recovery plans and the proof
            card. Start with the demo incident, or describe your own.
          </p>
          <div className="flex flex-wrap gap-3">
            <Button asChild>
              <Link to="/incident" state={DEMO_STATE}>
                Load the demo incident <ArrowRight aria-hidden />
              </Link>
            </Button>
            <Button asChild variant="outline">
              <Link to="/incident">Describe an incident</Link>
            </Button>
          </div>
        </div>
      </section>
    </div>
  )
}

function RunWorkspace({ runId }: { runId: string }) {
  const [selection, setSelection] = useState<{ runId: string; scenarioId: string } | null>(null)
  const selectedId = selection?.runId === runId ? selection.scenarioId : null

  return (
    <div className="flex min-h-full flex-col gap-3 p-3">
      <h1 className="sr-only">Workspace for run {runId}</h1>
      <div className="flex h-9 shrink-0 items-center gap-2 rounded-md border border-border-strong bg-card px-3 text-sm">
        <span className="text-xs font-semibold tracking-wider text-muted-foreground uppercase">Run</span>
        <span className="font-mono" data-testid="run-id">
          {runId}
        </span>
      </div>

      <Clarification key={runId} runId={runId} />

      <div className="grid h-[min(640px,70vh)] min-h-[480px] shrink-0 grid-cols-[minmax(260px,320px)_minmax(0,1fr)_minmax(280px,340px)] gap-3">
        <Panel title="Trace" icon={ListTree}>
          <RunTrace key={runId} runId={runId} onCompare={showScenarioLab} />
        </Panel>

        {/* Network and Inspector belong to Aya 2 (VIS tickets): placeholders only. */}
        <Panel title="Network" icon={Network}>
          <EmptyState
            icon={Network}
            title="Dependency graph"
            description="The network view will appear here."
            className="h-full"
          />
        </Panel>

        <Panel title="Inspector" icon={PanelRight}>
          <EmptyState icon={PanelRight} title="Nothing selected" description="Select a node to inspect it." />
        </Panel>
      </div>

      <div className="grid shrink-0 grid-cols-[minmax(0,1fr)_minmax(300px,380px)] items-start gap-3">
        <Panel id={LAB_ID} title="Scenario Lab" icon={FlaskConical} className="focus-visible:outline-none">
          <ScenarioLab
            key={runId}
            runId={runId}
            selectedId={selectedId}
            onSelect={(scenarioId) => setSelection({ runId, scenarioId })}
          />
        </Panel>
        <Panel title="Proof card" icon={FileCheck2}>
          <ProofCard key={runId} runId={runId} selectedId={selectedId} />
        </Panel>
      </div>
    </div>
  )
}
