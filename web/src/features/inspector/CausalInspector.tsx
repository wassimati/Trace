import { useMemo, type ReactNode } from 'react'
import { applyScenario } from '@/features/graph/overlay'
import { STATUS_STYLE } from '@/features/graph/status'
import type { ScenarioDetail, WorldGraph } from '@/features/graph/types'
import { formatDelay, formatMinutes } from '@/features/timeline/time'
import { useWorkspace } from '@/state/workspace'
import { cn } from '@/ui/utils'
import { eventLabel, inspect } from './inspect'

const eur = (v: number) => `€${v.toLocaleString('en-US', { maximumFractionDigits: 2 })}`

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <>
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="font-mono">{children}</dd>
    </>
  )
}

function EvidenceButton({ id, t }: { id: string; t?: number }) {
  const focusEvent = useWorkspace((s) => s.focusEvent)
  const setTimeCursor = useWorkspace((s) => s.setTimeCursor)
  return (
    <button
      type="button"
      className="font-mono text-info underline-offset-2 hover:underline"
      onClick={() => {
        focusEvent(id)
        if (t !== undefined) setTimeCursor(t)
      }}
    >
      {id}
    </button>
  )
}

/** VIS-04: details, planned vs actual, binding constraint and causal path of the selected node. */
export function CausalInspector({ graph, scenario }: { graph: WorldGraph; scenario: ScenarioDetail | null }) {
  const selectedNodeId = useWorkspace((s) => s.selectedNodeId)
  const node = useMemo(
    () => applyScenario(graph, scenario).nodes.find((n) => n.id === selectedNodeId) ?? null,
    [graph, scenario, selectedNodeId],
  )
  const info = useMemo(
    () => (scenario && selectedNodeId ? inspect(scenario, selectedNodeId) : null),
    [scenario, selectedNodeId],
  )
  const eventTime = useMemo(
    () => new Map((scenario?.result.events ?? []).map((e) => [e.id, e.t])),
    [scenario],
  )

  if (!node) {
    return (
      <aside aria-label="Inspector" className="rounded-lg border bg-card p-4 text-sm text-muted-foreground">
        Click any box in the map to see why it is affected, traced back to where it started.
      </aside>
    )
  }

  const st = STATUS_STYLE[node.status]
  const StatusIcon = st.icon
  const leg = info?.leg ?? null
  const ship = info?.shipment ?? null
  const chain = info?.chain

  return (
    <aside aria-label="Inspector" className="space-y-4 rounded-lg border bg-card p-4 text-sm">
      <header>
        <p className="text-xs uppercase tracking-wide text-muted-foreground">{node.kind.toLowerCase()}</p>
        <h2 className="font-mono text-lg font-semibold">{node.id}</h2>
        <p className="text-muted-foreground">{node.label}</p>
        <p className={cn('mt-1 flex items-center gap-1 font-medium', st.text)}>
          <StatusIcon className="size-4" aria-hidden /> {st.label}
          {node.delay_min > 0 && <span className="font-mono">{formatDelay(node.delay_min)}</span>}
        </p>
      </header>

      {!scenario && (
        <p className="text-muted-foreground">Base world — select a scenario to see simulated timings.</p>
      )}

      {leg && (
        <section aria-label="Leg timing">
          <h3 className="mb-1 font-semibold">Planned vs actual</h3>
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-0.5">
            <Row label="Vehicle / driver">{leg.vehicle_id} / {leg.driver_id}</Row>
            <Row label="Loading start">{formatMinutes(leg.planned_load_start)} → {formatMinutes(leg.load_start)}</Row>
            <Row label="Departure">{formatMinutes(leg.planned_dep)} → {formatMinutes(leg.dep)}</Row>
            <Row label="Unload end">{formatMinutes(leg.planned_unload_end)} → {formatMinutes(leg.unload_end)}</Row>
            <Row label="Delay">{formatDelay(leg.delay_min)}</Row>
            <Row label="Binding constraint">{leg.binding_constraint ?? '—'}</Row>
            <Row label="Slack consumed">{leg.slack_consumed_min} min</Row>
            <Row label="Upstream event">
              {leg.cause_event_id ? <EvidenceButton id={leg.cause_event_id} t={eventTime.get(leg.cause_event_id)} /> : '—'}
            </Row>
          </dl>
        </section>
      )}

      {ship && (
        <section aria-label="Shipment outcome">
          <h3 className="mb-1 font-semibold">Outcome</h3>
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-0.5">
            <Row label="Priority">{ship.priority}</Row>
            <Row label="Status">{ship.status.replaceAll('_', ' ').toLowerCase()}</Row>
            <Row label="Deadline">{formatMinutes(ship.deadline)}</Row>
            <Row label="Delivered">{formatMinutes(ship.delivered_at)}</Row>
            <Row label="Late">{ship.late_min} min</Row>
            <Row label="Penalty">{eur(ship.penalty_eur)}</Row>
            {ship.missed_connection_leg_id && <Row label="Missed connection">{ship.missed_connection_leg_id}</Row>}
            <Row label="Upstream event">
              {ship.cause_event_id ? <EvidenceButton id={ship.cause_event_id} t={eventTime.get(ship.cause_event_id)} /> : '—'}
            </Row>
          </dl>
        </section>
      )}

      {chain && chain.events.length > 0 && (
        <section aria-label="Causal path">
          <h3 className="mb-1 font-semibold">Causal path</h3>
          {chain.summary && <p className="mb-2 text-muted-foreground">{chain.summary}</p>}
          <ol className="space-y-1 border-l pl-3">
            {chain.events.map((e) => (
              <li key={e.id} className="flex flex-wrap items-baseline gap-x-2">
                <span className="font-mono text-xs text-muted-foreground">{formatMinutes(e.t)}</span>
                <span>
                  {eventLabel(e.type)} <span className="font-mono">{e.entity_id}</span>
                </span>
                <EvidenceButton id={e.id} t={e.t} />
              </li>
            ))}
          </ol>
          {chain.missingIds.length > 0 && (
            <p className="mt-2 text-danger">
              Evidence not found in this result: <span className="font-mono">{chain.missingIds.join(', ')}</span>
            </p>
          )}
        </section>
      )}

      {node.evidence_ids.length > 0 && (
        <section aria-label="Evidence">
          <h3 className="mb-1 font-semibold">Evidence</h3>
          <p className="flex flex-wrap gap-2">
            {node.evidence_ids.map((id) => (
              <EvidenceButton key={id} id={id} t={eventTime.get(id)} />
            ))}
          </p>
        </section>
      )}
    </aside>
  )
}
