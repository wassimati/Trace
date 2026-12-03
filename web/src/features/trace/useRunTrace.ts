import { useCallback, useEffect, useRef, useState } from 'react'
import { getEvents } from '@/api/client'
import { lastSeq, mergeEvents } from '@/api/events'
import type { RunEvent, RunEventType } from '@/api/types'

/** Event types after which the run emits nothing more (docs/api-contracts.md, RunStatus). */
export const TERMINAL_EVENT_TYPES: ReadonlySet<RunEventType> = new Set([
  'RUN_COMPLETED',
  'RUN_FAILED',
  'RUN_CANCELLED',
  'CLARIFICATION_REQUESTED',
])

export const DEFAULT_POLL_MS = 1500

export type TracePhase = 'loading' | 'polling' | 'finished' | 'error'

export interface RunTrace {
  events: RunEvent[]
  phase: TracePhase
  error: unknown
  /** Resume polling after an error, keeping the events already received. */
  retry: () => void
}

/**
 * Polls GET /runs/{id}/events?after_seq=N through the client until a terminal event
 * arrives, merging pages with de-duplication on (run_id, seq). Stops on error (no
 * unbounded retries) and on unmount. Mount with `key={runId}` so a new run starts clean.
 */
export function useRunTrace(runId: string, pollMs = DEFAULT_POLL_MS): RunTrace {
  const [events, setEvents] = useState<RunEvent[]>([])
  const [phase, setPhase] = useState<TracePhase>('loading')
  const [error, setError] = useState<unknown>(null)
  const [attempt, setAttempt] = useState(0)
  const eventsRef = useRef<RunEvent[]>([])

  useEffect(() => {
    let cancelled = false
    let timer: ReturnType<typeof setTimeout> | undefined

    async function tick() {
      try {
        const page = await getEvents(runId, lastSeq(eventsRef.current))
        if (cancelled) return
        const merged = mergeEvents(eventsRef.current, page)
        eventsRef.current = merged
        setEvents(merged)
        if (merged.some((e) => TERMINAL_EVENT_TYPES.has(e.type))) {
          setPhase('finished')
          return
        }
        setPhase('polling')
        timer = setTimeout(tick, pollMs)
      } catch (e) {
        if (cancelled) return
        setError(e)
        setPhase('error')
      }
    }

    void tick()

    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [runId, pollMs, attempt])

  const retry = useCallback(() => {
    setError(null)
    setPhase(eventsRef.current.length ? 'polling' : 'loading')
    setAttempt((n) => n + 1)
  }, [])

  return { events, phase, error, retry }
}
