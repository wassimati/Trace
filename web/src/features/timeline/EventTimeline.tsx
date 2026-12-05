import { Pause, Play } from 'lucide-react'
import { useEffect, useMemo, useRef } from 'react'
import type { ScenarioDetail, SimulationEvent } from '@/features/graph/types'
import { eventLabel } from '@/features/inspector/inspect'
import { useWorkspace } from '@/state/workspace'
import { cn } from '@/ui/utils'
import { eventRange, sortEvents } from './derive'
import { playbackStops } from './playback'
import { usePlayback } from './usePlayback'
import { formatMinutes } from './time'

/**
 * Brings a row into view by scrolling the event list only. scrollIntoView would also scroll
 * the page, which jumps the whole workspace while the day plays.
 */
function revealRow(list: HTMLElement | null, row: HTMLElement | null | undefined) {
  if (!list || !row) return
  const top = row.offsetTop
  const bottom = top + row.offsetHeight
  if (top < list.scrollTop) list.scrollTop = top
  else if (bottom > list.scrollTop + list.clientHeight) list.scrollTop = bottom - list.clientHeight
}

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

/**
 * VIS-03: chronological simulation events + time scrubber (simulation clock, not wall-clock),
 * with "Play the day". Keyed by scenario so switching plans always stops playback.
 */
export function EventTimeline({ scenario }: { scenario: ScenarioDetail | null }) {
  return <Timeline key={scenario?.summary.scenario_id ?? 'none'} scenario={scenario} />
}

function Timeline({ scenario }: { scenario: ScenarioDetail | null }) {
  const timeCursor = useWorkspace((s) => s.timeCursor)
  const focusedEventId = useWorkspace((s) => s.focusedEventId)
  const selectNode = useWorkspace((s) => s.selectNode)
  const focusEvent = useWorkspace((s) => s.focusEvent)

  const events = useMemo(() => sortEvents(scenario?.result.events ?? []), [scenario])
  const range = eventRange(events)
  const stops = useMemo(() => playbackStops(events), [events])
  const listRef = useRef<HTMLOListElement>(null)
  const { playing, play, pause, seek } = usePlayback('timeline', stops)

  // While playing, keep the latest revealed event in view.
  useEffect(() => {
    if (!playing || timeCursor === null) return
    const list = listRef.current
    const rows = list?.querySelectorAll<HTMLElement>('[data-future="false"]')
    revealRow(list, rows?.[rows.length - 1])
  }, [playing, timeCursor])


  useEffect(() => {
    if (!focusedEventId) return
    const list = listRef.current
    revealRow(list, list?.querySelector<HTMLElement>(`[data-event-id="${focusedEventId}"]`))
  }, [focusedEventId])

  if (!scenario || !range) {
    return (
      <section aria-label="Temporal replay" className="rounded-lg border bg-card p-4 text-sm text-muted-foreground">
        {scenario ? 'This scenario has no simulation events.' : 'Select a scenario to replay its simulated events.'}
      </section>
    )
  }

  const [, max] = range
  const min = stops[0] ?? range[0]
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
            className="inline-flex items-center gap-1 rounded border border-primary bg-primary px-2.5 py-1 font-semibold text-primary-foreground"
            onClick={playing ? pause : play}
            aria-pressed={playing}
            data-testid="play-day"
          >
            {playing ? <Pause className="size-3.5" aria-hidden /> : <Play className="size-3.5" aria-hidden />}
            {playing ? 'Pause' : 'Play the day'}
          </button>
          <button
            type="button"
            className="rounded border px-2 py-1 disabled:opacity-40"
            disabled={prev === undefined}
            onClick={() => prev !== undefined && seek(prev)}
          >
            ◀ Previous event
          </button>
          <button
            type="button"
            className="rounded border px-2 py-1 disabled:opacity-40"
            disabled={next === undefined}
            onClick={() => next !== undefined && seek(next)}
          >
            Next event ▶
          </button>
          <button
            type="button"
            className="rounded border px-2 py-1 disabled:opacity-40"
            disabled={timeCursor === null}
            onClick={() => seek(null)}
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
          onChange={(e) => seek(Number(e.target.value))}
          className="w-full accent-[var(--trace-primary)]"
        />
        <span className="font-mono text-xs text-muted-foreground">{formatMinutes(max)}</span>
      </div>
      <ol ref={listRef} className="relative max-h-64 overflow-y-auto px-2 py-2 text-sm" aria-label="Simulation events">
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
