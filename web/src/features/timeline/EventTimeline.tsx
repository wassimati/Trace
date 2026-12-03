import { useEffect, useMemo, useRef } from 'react'
import type { ScenarioDetail, SimulationEvent } from '@/features/graph/types'
import { eventLabel } from '@/features/inspector/inspect'
import { useWorkspace } from '@/state/workspace'
import { cn } from '@/ui/utils'
import { eventRange, sortEvents } from './derive'
import { formatMinutes } from './time'

function tone(e: SimulationEvent): string {
  switch (e.type) {
    case 'INCIDENT_APPLIED':
    case 'CONNECTION_MISSED':
    case 'SHIPMENT_UNFULFILLED':
    case 'LEG_CANCELLED':
      return 'text-danger'
    case 'SHIPMENT_DELIVERED':
      return typeof e.detail?.late_min === 'number' && e.detail.late_min > 0
        ? 'text-warning'
        : 'text-success'
    default:
      return 'text-muted-foreground'
  }
}

/** VIS-03: chronological simulation events + time scrubber (simulation clock, not wall-clock). */
export function EventTimeline({ scenario }: { scenario: ScenarioDetail | null }) {
  const timeCursor = useWorkspace((s) => s.timeCursor)
  const focusedEventId = useWorkspace((s) => s.focusedEventId)
  const setTimeCursor = useWorkspace((s) => s.setTimeCursor)
  const selectNode = useWorkspace((s) => s.selectNode)
  const focusEvent = useWorkspace((s) => s.focusEvent)

  const events = useMemo(() => sortEvents(scenario?.result.events ?? []), [scenario])
  const range = eventRange(events)
  const listRef = useRef<HTMLOListElement>(null)

  useEffect(() => {
    if (!focusedEventId) return
    const row = listRef.current?.querySelector<HTMLElement>(`[data-event-id="${focusedEventId}"]`)
    row?.scrollIntoView?.({ block: 'nearest' })
  }, [focusedEventId])

  if (!scenario || !range) {
    return (
      <section aria-label="Temporal replay" className="rounded-lg border bg-card p-4 text-sm text-muted-foreground">
        {scenario ? 'This scenario has no simulation events.' : 'Select a scenario to replay its simulated events.'}
      </section>
    )
  }

  const [min, max] = range
  const cursor = timeCursor ?? max
  const times = [...new Set(events.map((e) => e.t))]
  const prev = [...times].reverse().find((t) => t < cursor)
  const next = times.find((t) => t > cursor)

  return (
    <section aria-label="Temporal replay" className="rounded-lg border bg-card">
      <div className="flex flex-wrap items-center gap-3 border-b px-4 py-2">
        <h2 className="text-sm font-semibold">Temporal replay</h2>
        <span className="font-mono text-sm" aria-live="polite" data-testid="time-cursor">
          {timeCursor === null ? `Final state (${formatMinutes(max)})` : formatMinutes(cursor)}
        </span>
        <div className="ml-auto flex items-center gap-2 text-xs">
          <button
            type="button"
            className="rounded border px-2 py-1 disabled:opacity-40"
            disabled={prev === undefined}
            onClick={() => prev !== undefined && setTimeCursor(prev)}
          >
            ◀ Previous event
          </button>
          <button
            type="button"
            className="rounded border px-2 py-1 disabled:opacity-40"
            disabled={next === undefined}
            onClick={() => next !== undefined && setTimeCursor(next)}
          >
            Next event ▶
          </button>
          <button
            type="button"
            className="rounded border px-2 py-1 disabled:opacity-40"
            disabled={timeCursor === null}
            onClick={() => setTimeCursor(null)}
          >
            Final state
          </button>
        </div>
      </div>
      <div className="flex items-center gap-3 px-4 pt-3">
        <span className="font-mono text-xs text-muted-foreground">{formatMinutes(min)}</span>
        <input
          type="range"
          aria-label="Simulation time"
          aria-valuetext={formatMinutes(cursor)}
          min={min}
          max={max}
          step={5}
          value={cursor}
          onChange={(e) => setTimeCursor(Number(e.target.value))}
          className="w-full accent-[var(--trace-primary)]"
        />
        <span className="font-mono text-xs text-muted-foreground">{formatMinutes(max)}</span>
      </div>
      <ol ref={listRef} className="max-h-64 overflow-y-auto px-2 py-2 text-sm" aria-label="Simulation events">
        {events.map((e) => {
          const future = e.t > cursor
          return (
            <li
              key={e.id}
              data-event-id={e.id}
              data-future={future}
              className={cn(
                'grid grid-cols-[3.5rem_3.5rem_1fr_auto] items-center gap-2 rounded px-2 py-1',
                future && 'opacity-40',
                e.id === focusedEventId && 'bg-primary-soft',
              )}
            >
              <span className="font-mono text-xs text-muted-foreground">{formatMinutes(e.t)}</span>
              <button
                type="button"
                className="text-left font-mono text-xs text-info underline-offset-2 hover:underline"
                onClick={() => focusEvent(e.id)}
              >
                {e.id}
              </button>
              <span className={cn('truncate', tone(e))}>
                {eventLabel(e.type)}{' '}
                <button
                  type="button"
                  className="font-mono text-foreground underline-offset-2 hover:underline"
                  onClick={() => selectNode(e.entity_id)}
                >
                  {e.entity_id}
                </button>
                {future && <span className="sr-only"> (after the time cursor)</span>}
              </span>
              {e.cause_event_id ? (
                <button
                  type="button"
                  className="font-mono text-xs text-muted-foreground underline-offset-2 hover:underline"
                  onClick={() => focusEvent(e.cause_event_id ?? null)}
                  aria-label={`Caused by ${e.cause_event_id}`}
                >
                  ← {e.cause_event_id}
                </button>
              ) : (
                <span />
              )}
            </li>
          )
        })}
      </ol>
    </section>
  )
}
