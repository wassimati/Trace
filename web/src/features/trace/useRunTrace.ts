import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiRequestError, getEvents } from '@/api/client'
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
/** Waits before automatic retry 1, 2 and 3 of a failed poll. Bounded: then the error shows. */
export const DEFAULT_RETRY_DELAYS_MS: readonly number[] = [1000, 2000, 4000]

/** Errors that will not fix themselves are shown at once instead of retried. */
const PERMANENT_CODES = new Set(['NOT_FOUND', 'NOT_IMPLEMENTED', 'VALIDATION_ERROR'])

export function isRetryable(error: unknown): boolean {
  return !(error instanceof ApiRequestError && PERMANENT_CODES.has(error.code))
}

export type TracePhase = 'loading' | 'polling' | 'finished' | 'error'

export interface RunTrace {
  events: RunEvent[]
  phase: TracePhase
  error: unknown
  /** Automatic retry in progress after a failed poll (1-based), or 0. */
  retryAttempt: number
  /** Resume polling after an error, keeping the events already received. */
  retry: () => void
}

export interface RunTraceOptions {
  pollMs?: number
  retryDelaysMs?: readonly number[]
}

/**
 * Polls GET /runs/{id}/events?after_seq=N through the client until a terminal event
 * arrives, merging pages with de-duplication on (run_id, seq). A failed poll is retried
 * automatically with backoff (1 s, 2 s, 4 s); the count resets after any successful poll.
 * Stops on a terminal event, on an error that outlasts the retries, and on unmount.
 * Mount with `key={runId}` so a new run starts clean.
 */
export function useRunTrace(runId: string, options: RunTraceOptions = {}): RunTrace {
  const { pollMs = DEFAULT_POLL_MS, retryDelaysMs = DEFAULT_RETRY_DELAYS_MS } = options
  const [events, setEvents] = useState<RunEvent[]>([])
  const [phase, setPhase] = useState<TracePhase>('loading')
  const [error, setError] = useState<unknown>(null)
  const [retryAttempt, setRetryAttempt] = useState(0)
  const [attempt, setAttempt] = useState(0)
  const eventsRef = useRef<RunEvent[]>([])

  useEffect(() => {
    let cancelled = false
    let timer: ReturnType<typeof setTimeout> | undefined
    let failures = 0

    async function tick() {
      try {
        const page = await getEvents(runId, lastSeq(eventsRef.current))
        if (cancelled) return
        failures = 0
        setRetryAttempt(0)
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
        const delay = retryDelaysMs[failures]
        if (delay !== undefined && isRetryable(e)) {
          failures += 1
          setRetryAttempt(failures)
          timer = setTimeout(tick, delay)
          return
        }
        setRetryAttempt(0)
        setError(e)
        setPhase('error')
      }
    }

    void tick()

    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [runId, pollMs, retryDelaysMs, attempt])

  const retry = useCallback(() => {
    setError(null)
    setPhase(eventsRef.current.length ? 'polling' : 'loading')
    setAttempt((n) => n + 1)
  }, [])

  return { events, phase, error, retryAttempt, retry }
}
