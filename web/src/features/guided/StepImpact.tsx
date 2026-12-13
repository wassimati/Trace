import { useQuery } from '@tanstack/react-query'
import { ArrowRight, CircleCheck, CircleX, Clock, Euro, Network, Truck } from 'lucide-react'
import { Suspense, lazy, useEffect, useState } from 'react'
import { getWorldGraph } from '@/api/client'
import type { RunView } from '@/api/types'
import { formatSimTime } from '@/features/overview/demo'
import { scenarioDetailQuery } from '@/features/scenarios/scenarioDisplay'
import { formatEur } from '@/features/trace/eventDisplay'
import { useWorkspace } from '@/state/workspace'
import { Button } from '@/ui/primitives/button'
import { LoadingState } from '@/ui/states'
import { EntityTag } from './EntityTag'
import { plainGraph, type WorldIndex } from './labels'
import { affectedShipments, impactOf } from './story'

const DependencyGraph = lazy(() =>
  import('@/features/graph/DependencyGraph').then((m) => ({ default: m.DependencyGraph })),
)


/** Step 2: what happens if nothing is done, in big numbers, then the affected chain. */
export function StepImpact({ runId, run, world }: { runId: string; run: RunView; world: WorldIndex | undefined }) {
  const baseline = run.baseline!
  const impact = impactOf(baseline)
  const detail = useQuery(scenarioDetailQuery(runId, baseline.scenario_id))
  const graph = useQuery({ queryKey: ['world-graph'], queryFn: getWorldGraph, retry: false, staleTime: Infinity })
  const affectedOnly = useWorkspace((s) => s.affectedOnly)
  const setAffectedOnly = useWorkspace((s) => s.setAffectedOnly)
  const reset = useWorkspace((s) => s.reset)
  const hasOverlay = detail.isSuccess
  // The map is a detail: the numbers and the list above already say what happens.
  const [showMap, setShowMap] = useState(false)

  // Aya 2's shared store drives her graph: show only the affected chain here, and leave it clean.
  useEffect(() => {
    reset()
    setAffectedOnly(true)
    return reset
  }, [runId, reset, setAffectedOnly])

  const truck = run.incident?.target_vehicle_id
  const shipments = affectedShipments(detail.data)

  return (
    <div className="space-y-6">
      {impact.none ? (
        <p className="flex items-center gap-3 rounded-lg border border-recovery/40 bg-recovery-soft p-4 text-[15px] font-medium">
          <CircleCheck className="size-6 text-recovery" aria-hidden /> Nothing is affected: every shipment still arrives on time.
        </p>
      ) : (
        <ol aria-label="Impact if nothing is done" className="flex flex-wrap items-stretch gap-3">
          <Figure icon={Truck} tone="danger" value="1 truck" label={truck ? `Truck ${truck} is down` : 'is down'} />
          <Arrow />
          {impact.notDelivered > 0 && (
            <Figure icon={CircleX} tone="danger" value={`${impact.notDelivered}`} label={impact.notDelivered === 1 ? 'shipment not delivered' : 'shipments not delivered'} />
          )}
          {impact.late > 0 && (
            <Figure icon={Clock} tone="warning" value={`${impact.late}`} label={impact.late === 1 ? 'shipment late' : 'shipments late'} />
          )}
          <Arrow />
          <Figure icon={Euro} tone="danger" value={formatEur(impact.costEur)} label="at risk if nothing is done" big />
        </ol>
      )}

      {shipments.length > 0 && (
        <section aria-labelledby="affected-h">
          <h2 id="affected-h" className="mb-2 text-[13px] font-semibold">
            Shipments that suffer
          </h2>
          <ul className="grid gap-2 sm:grid-cols-2">
            {shipments.map((o) => (
              <li key={o.shipment_id} className="flex items-start justify-between gap-3 rounded-lg border border-border bg-card p-3">
                <EntityTag id={o.shipment_id} world={world} />
                {o.status === 'UNFULFILLED' ? (
                  <span className="inline-flex shrink-0 items-center gap-1 text-[13px] font-semibold text-danger">
                    <CircleX className="size-4" aria-hidden /> Not delivered
                  </span>
                ) : (
                  <span className="inline-flex shrink-0 items-center gap-1 text-[13px] font-semibold text-warning">
                    <Clock className="size-4" aria-hidden /> {o.late_min} min late
                    {o.delivered_at != null && <span className="sr-only">, arrives {formatSimTime(o.delivered_at)}</span>}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section aria-labelledby="chain-h" className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="chain-h" className="flex items-center gap-2 text-[13px] font-semibold">
            <Network className="size-4 text-muted-foreground" aria-hidden />
            {affectedOnly ? 'The chain reaction on the map' : 'The whole network on the map'}
          </h2>
          <div className="flex gap-2">
            {showMap && (
              <Button type="button" variant="outline" size="sm" onClick={() => setAffectedOnly(!affectedOnly)} aria-pressed={!affectedOnly}>
                {affectedOnly ? 'Show full network' : 'Show only what is affected'}
              </Button>
            )}
            <Button type="button" variant="outline" size="sm" onClick={() => setShowMap(!showMap)} aria-expanded={showMap}>
              {showMap ? 'Hide the map' : 'Show the map'}
            </Button>
          </div>
        </div>
        {showMap && (
          <p className="text-[13px] text-muted-foreground">
            Each box is a truck, a route or a shipment; the highlighted ones are what the breakdown affects.
          </p>
        )}
        {showMap && !hasOverlay && !detail.isPending && (
          <p className="text-[13px] text-muted-foreground">
            The details of what happens if nothing is done are not available here, so the map shows the network as planned.
          </p>
        )}
        {!showMap ? null : graph.isSuccess ? (
          // Aya 2's canvas fills its parent (flex-1, as in the workspace): give it a sized flex parent.
          <div className="flex h-[480px] flex-col [&>section]:min-h-0 [&>section]:flex-1">
            <Suspense fallback={<LoadingState label="Loading the map…" />}>
              <DependencyGraph graph={plainGraph(graph.data, world)} scenario={detail.data ?? null} height={420} />
            </Suspense>
          </div>
        ) : graph.isPending ? (
          <LoadingState label="Loading the map…" />
        ) : (
          <p className="text-[13px] text-muted-foreground">The network map is not available right now.</p>
        )}
      </section>
    </div>
  )
}

function Figure({
  icon: Icon,
  tone,
  value,
  label,
  big,
}: {
  icon: typeof Truck
  tone: 'danger' | 'warning'
  value: string
  label: string
  big?: boolean
}) {
  const color = tone === 'danger' ? 'border-danger/40 bg-danger-soft text-danger' : 'border-warning/40 bg-warning-soft text-warning'
  return (
    <li className={`flex min-w-36 flex-col justify-center rounded-lg border p-3 ${color}`}>
      <span className="flex items-center gap-2">
        <Icon className="size-5" aria-hidden />
        <span className={`font-mono font-semibold text-foreground ${big ? 'text-4xl' : 'text-3xl'}`}>{value}</span>
      </span>
      <span className="mt-1 text-[13px] font-medium">{label}</span>
    </li>
  )
}

function Arrow() {
  return (
    <li aria-hidden className="flex items-center text-muted-foreground">
      <ArrowRight className="size-5" />
    </li>
  )
}
