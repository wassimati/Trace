import { FlaskConical, ListTree, Network, PanelRight } from 'lucide-react'
import { useParams } from 'react-router'
import { Panel } from '@/ui/panel'
import { EmptyState } from '@/ui/states'

/**
 * Impact workspace layout (Team Playbook p.8): Trace left, Network centre, Inspector right,
 * Scenario Lab below the network. Regions are empty until their tickets land:
 * Trace FE-04 and Scenario Lab FE-05 (Aya 1); Network and Inspector (Aya 2).
 * `/workspace/:runId` only shows the run id for now; it loads no run data yet.
 */
export function WorkspacePage() {
  const { runId } = useParams()

  return (
    <div className="flex h-full min-h-[640px] flex-col gap-3 p-3">
      {runId && (
        <div className="flex h-9 shrink-0 items-center gap-2 rounded-md border bg-card px-3 text-sm">
          <span className="text-muted-foreground">Run</span>
          <span className="font-mono" data-testid="run-id">
            {runId}
          </span>
        </div>
      )}

      <div className="grid min-h-0 flex-1 grid-cols-[minmax(260px,320px)_minmax(0,1fr)_minmax(280px,340px)] gap-3">
        <Panel title="Trace">
          <EmptyState
            icon={ListTree}
            title={runId ? 'Run trace not shown yet' : 'No run yet'}
            description={
              runId ? 'Events for this run are not displayed yet.' : 'Run events will appear here once a run starts.'
            }
          />
        </Panel>

        <div className="grid min-h-0 grid-rows-[minmax(0,3fr)_minmax(0,2fr)] gap-3">
          <Panel title="Network">
            <EmptyState
              icon={Network}
              title="No incident loaded"
              description="The dependency graph will appear here."
              className="h-full"
            />
          </Panel>
          <Panel title="Scenario Lab">
            <EmptyState
              icon={FlaskConical}
              title="No scenarios evaluated"
              description="Recovery plans evaluated by the engine will be compared here."
              className="h-full"
            />
          </Panel>
        </div>

        <Panel title="Inspector">
          <EmptyState icon={PanelRight} title="Nothing selected" description="Select a node to inspect it." />
        </Panel>
      </div>
    </div>
  )
}
