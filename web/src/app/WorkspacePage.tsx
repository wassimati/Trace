import { useQuery } from '@tanstack/react-query'
import { ArrowRight, FileCheck2, FlaskConical, ListTree, Network, PanelRight, Truck } from 'lucide-react'
import { Suspense, lazy, useEffect } from 'react'
import { Link, useParams } from 'react-router'
import { ApiRequestError, getRun, getWorldGraph } from '@/api/client'
import type { ScenarioDetail } from '@/api/types'
import { ProofCard } from '@/features/decision/ProofCard'
import { EvidenceTable } from '@/features/evidence/EvidenceTable'
import { OriginBadge } from '@/features/graph/OriginBadge'
import { Clarification } from '@/features/incident/Clarification'
import { DEMO_STATE, WRITE_STATE } from '@/features/overview/demo'
import { CausalInspector } from '@/features/inspector/CausalInspector'
import { orderScenarios, scenarioDetailQuery } from '@/features/scenarios/scenarioDisplay'
import { EventTimeline } from '@/features/timeline/EventTimeline'
import { RunTrace } from '@/features/trace/RunTrace'
import { Panel } from '@/ui/panel'
import { Button } from '@/ui/primitives/button'
import { EmptyState, LoadingState } from '@/ui/states'
import { useDocumentTitle } from '@/ui/useDocumentTitle'
import { useWorkspace } from '@/state/workspace'

const LAB_ID = 'scenario-lab'

// The two heavy screens load on demand, in their own chunks: the graph brings React Flow and
// dagre, the Lab its comparison table. The page around them renders at once.
const DependencyGraph = lazy(() =>
  import('@/features/graph/DependencyGraph').then((m) => ({ default: m.DependencyGraph })),
)
const QuickFixVsTrace = lazy(() =>
  import('@/features/graph/QuickFixVsTrace').then((m) => ({ default: m.QuickFixVsTrace })),
)
const ScenarioLab = lazy(() => import('@/features/scenarios/ScenarioLab').then((m) => ({ default: m.ScenarioLab })))

function showScenarioLab() {
  const lab = document.getElementById(LAB_ID)
  lab?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
  lab?.focus({ preventScroll: true })
}

/**
 * Impact workspace layout (Team Playbook p.8): Trace left, Network centre, Inspector right,
 * Scenario Lab and proof card across the bottom. Trace FE-04 and Scenario Lab FE-05 (Aya 1);
 * graph, inspector, replay and evidence (Aya 2). One selected scenario drives every panel through
 * Aya 2's shared store (`useWorkspace().activeScenarioId`). Without a run, one message replaces
 * the panels.
 */
export function WorkspacePage() {
  const { runId } = useParams()
  useDocumentTitle(runId ? `Run ${runId}` : 'Workspace')
  return runId ? <RunWorkspace runId={runId} /> : <NoRun />
}

function NoRun() {
  return (
    <div className="mx-auto flex min-h-full max-w-xl items-center px-4 py-10 sm:px-6">
      <section
        aria-labelledby="no-run-h"
        className="w-full overflow-hidden rounded-card border border-border bg-card shadow-card"
      >
        <div className="flex items-center gap-2 px-6 pt-5 text-[11px] font-semibold tracking-wider text-primary uppercase">
          <Truck className="size-4" aria-hidden /> Workspace
        </div>
        <div className="space-y-4 px-6 pt-2 pb-6 text-[13px]">
          <h1 id="no-run-h" className="text-[22px] leading-tight font-semibold tracking-tight">
            No run open
          </h1>
          <p className="text-muted-foreground">
            The workspace shows one run: its trace, the network impact, the compared recovery plans and the proof
            card. Report a breakdown first; its result links here.
          </p>
          <div className="flex flex-wrap gap-3">
            <Button asChild>
              <Link to="/guided" state={WRITE_STATE}>
                Report a breakdown <ArrowRight aria-hidden />
              </Link>
            </Button>
            <Button asChild variant="outline">
              <Link to="/guided" state={DEMO_STATE}>
                Try the demo breakdown
              </Link>
            </Button>
          </div>
        </div>
      </section>
    </div>
  )
}

function RunWorkspace({ runId }: { runId: string }) {
  const activeScenarioId = useWorkspace((s) => s.activeScenarioId)
  const selectScenario = useWorkspace((s) => s.selectScenario)
  const resetWorkspace = useWorkspace((s) => s.reset)

  // Same query keys as the trace and the Lab: one cache, no extra requests.
  const run = useQuery({ queryKey: ['run', runId], queryFn: ({ signal }) => getRun(runId, { signal }), retry: false })
  const recommendedId = run.data?.recommendation?.scenario_id ?? null
  const activeSummary = orderScenarios(run.data).find((s) => s.scenario_id === activeScenarioId)
  const detail = useQuery({
    ...scenarioDetailQuery(runId, activeScenarioId ?? ''),
    enabled: activeScenarioId !== null,
  })
  const activeDetail = activeScenarioId !== null ? (detail.data ?? null) : null
  const graph = useQuery({ queryKey: ['world-graph'], queryFn: getWorldGraph, retry: false, staleTime: Infinity })

  // The shared store (Aya 2) outlives the page: start every run clean, and leave it clean.
  useEffect(() => {
    resetWorkspace()
    return resetWorkspace
  }, [runId, resetWorkspace])
  // Once the run is ranked, show the recommended scenario everywhere unless one is chosen.
  useEffect(() => {
    if (recommendedId && useWorkspace.getState().activeScenarioId === null) selectScenario(recommendedId)
  }, [recommendedId, selectScenario])

  return (
    <div className="flex min-h-full flex-col gap-4 p-4 lg:p-5">
      <h1 className="sr-only">Workspace for run {runId}</h1>
      <div className="flex min-h-11 shrink-0 flex-wrap items-center gap-x-6 gap-y-1 rounded-card border border-border bg-card px-4 py-2 text-[13px] shadow-card">
        <span className="flex items-center gap-2">
          <span className="text-[11px] font-semibold tracking-wider text-muted-foreground uppercase">Run</span>
          <span className="font-mono" data-testid="run-id">
            {runId}
          </span>
        </span>
        <ShowingScenario
          label={activeSummary?.label}
          detail={activeDetail}
          detailMissing={activeScenarioId !== null && detail.isError}
        />
        <Link
          to={`/guided/${encodeURIComponent(runId)}/happened`}
          className="ml-auto font-medium text-primary underline-offset-4 hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
        >
          Back to the plain summary
        </Link>
      </div>

      <Clarification key={runId} runId={runId} />

      <div className="grid shrink-0 grid-cols-1 gap-4 xl:h-[640px] xl:grid-cols-[minmax(260px,320px)_minmax(0,1fr)_minmax(280px,340px)]">
        <Panel title="Trace" icon={ListTree}>
          <RunTrace key={runId} runId={runId} onCompare={showScenarioLab} />
        </Panel>

        {/* Network and inspector: Aya 2's components (VIS-01…04), fed through the API client. */}
        <div className="flex min-h-0 flex-col [&>section]:flex-1">
          {graph.isSuccess ? (
            <Suspense
              fallback={
                <Panel title="Network" icon={Network} className="flex-1">
                  <LoadingState label="Loading the network view…" />
                </Panel>
              }
            >
              <DependencyGraph graph={graph.data} scenario={activeDetail} height={540} />
            </Suspense>
          ) : (
            <Panel title="Network" icon={Network} className="flex-1">
              <GraphState query={graph} />
            </Panel>
          )}
        </div>
        <div className="max-h-[640px] min-h-0 overflow-y-auto">
          {graph.isSuccess ? (
            <CausalInspector graph={graph.data} scenario={activeDetail} />
          ) : (
            <Panel title="Inspector" icon={PanelRight} className="h-full">
              <EmptyState icon={PanelRight} title="Nothing to inspect" description="The inspector needs the network graph." />
            </Panel>
          )}
        </div>
      </div>

      {/* Aya 2: the quick fix and TRACE's plan replayed side by side on one clock. */}
      <Suspense fallback={<LoadingState label="Loading the two futures…" />}>
        <QuickFixVsTrace runId={runId} />
      </Suspense>

      <div className="grid shrink-0 items-start gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <EventTimeline scenario={activeDetail} />
        <EvidenceTable scenario={activeDetail} />
      </div>

      <div className="grid shrink-0 grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(300px,380px)]">
        <Panel id={LAB_ID} title="Scenario Lab" icon={FlaskConical} className="focus-visible:outline-none">
          <Suspense fallback={<LoadingState label="Loading the Scenario Lab…" />}>
            <ScenarioLab key={runId} runId={runId} selectedId={activeScenarioId} onSelect={selectScenario} />
          </Suspense>
        </Panel>
        <Panel title="Proof card" icon={FileCheck2}>
          <ProofCard key={runId} runId={runId} selectedId={activeScenarioId} />
        </Panel>
      </div>
    </div>
  )
}

/** Which scenario the graph, inspector, replay and evidence show, with its origin. */
function ShowingScenario({
  label,
  detail,
  detailMissing,
}: {
  label?: string
  detail: ScenarioDetail | null
  detailMissing: boolean
}) {
  return (
    <span className="flex flex-wrap items-center gap-2" data-testid="showing">
      <span className="text-[11px] font-semibold tracking-wider text-muted-foreground uppercase">Showing</span>
      {!label ? (
        <span className="text-muted-foreground">Base world (no scenario selected)</span>
      ) : (
        <>
          <span className="font-medium">{label}</span>
          {detail && <OriginBadge origin={detail.result.origin} />}
          {detailMissing && (
            <span className="text-muted-foreground">
              · details not available: graph, replay and evidence show the base world
            </span>
          )}
        </>
      )}
    </span>
  )
}

function GraphState({ query }: { query: { isPending: boolean; error: unknown } }) {
  if (query.isPending) return <LoadingState label="Loading the network…" />
  const code = query.error instanceof ApiRequestError ? query.error.code : undefined
  return (
    <EmptyState
      icon={Network}
      title="Network view unavailable"
      description={
        code === 'NOT_IMPLEMENTED'
          ? 'The backend does not serve the dependency graph yet (GET /api/world/graph).'
          : `Could not load the dependency graph${code ? ` (${code})` : ''}.`
      }
      className="h-full"
    />
  )
}
