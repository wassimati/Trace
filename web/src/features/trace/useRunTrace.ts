import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiRequestError, StreamUnavailableError, getEvents, streamEvents } from '@/api/client'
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
/** Waits before automatic retry 1, 2 and 3 of a failed poll or a dropped stream. Bounded. */
export const DEFAULT_RETRY_DELAYS_MS: readonly number[] = [1000, 2000, 4000]

/** Errors that will not fix themselves are shown at once instead of retried. */
const PERMANENT_CODES = new Set(['NOT_FOUND', 'NOT_IMPLEMENTED', 'VALIDATION_ERROR'])

export function isRetryable(error: unknown): boolean {
  return !(error instanceof ApiRequestError && PERMANENT_CODES.has(error.code))
}

export type TracePhase = 'loading' | 'running' | 'finished' | 'error'
/** How events currently arrive: the live SSE stream, or polling (the fallback). */
export type TraceTransport = 'stream' | 'polling'

export interface RunTrace {
  events: RunEvent[]
  phase: TracePhase
  transport: TraceTransport
  error: unknown
  /** Automatic retry in progress after a failed poll or dropped stream (1-based), or 0. */
  retryAttempt: number
  /** Resume after an error, keeping the events already received. */
  retry: () => void
}

export interface RunTraceOptions {
  pollMs?: number
  retryDelaysMs?: readonly number[]
  /** Try the live stream first (default true). Polling is always the fallback. */
  streaming?: boolean
}

const isFinished = (events: RunEvent[]) => events.some((e) => TERMINAL_EVENT_TYPES.has(e.type))

/**
 * Run events until a terminal event arrives, de-duplicated on (run_id, seq).
 *
 * 1. Live stream first (fetch-based SSE). If it drops after delivering events, it reconnects
 *    with Last-Event-ID = last seq, with backoff (1 s, 2 s, 4 s).
 * 2. Polling `after_seq` when the stream cannot start (mock mode, 501, not an event stream,
 *    connection refused), or after the reconnects are used up. A failed poll is retried with the
 *    same backoff; the count resets after any success. Then the error shows with Try again.
 *
 * Stops on a terminal event, on an error that outlasts the retries, and on unmount.
 * Mount with `key={runId}` so a new run starts clean.
 */
export function useRunTrace(runId: string, options: RunTraceOptions = {}): RunTrace {
  const { pollMs = DEFAULT_POLL_MS, retryDelaysMs = DEFAULT_RETRY_DELAYS_MS, streaming = true } = options
  const [events, setEvents] = useState<RunEvent[]>([])
  const [phase, setPhase] = useState<TracePhase>('loading')
  const [transport, setTransport] = useState<TraceTransport>(streaming ? 'stream' : 'polling')
  const [error, setError] = useState<unknown>(null)
  const [retryAttempt, setRetryAttempt] = useState(0)
  const [attempt, setAttempt] = useState(0)
  const eventsRef = useRef<RunEvent[]>([])
  // Compare delays by value, so a caller passing a new array each render does not restart the run.
  const delaysKey = retryDelaysMs.join(',')

  useEffect(() => {
    let cancelled = false
    let finished = false
    let timer: ReturnType<typeof setTimeout> | undefined
    let failures = 0
    const controller = new AbortController()
    const delays = delaysKey ? delaysKey.split(',').map(Number) : []

    /** Merges new events; returns true once the run has finished. */
    function accept(page: RunEvent[]): boolean {
      const merged = mergeEvents(eventsRef.current, page)
      if (merged !== eventsRef.current) {
        eventsRef.current = merged
        setEvents(merged)
      }
      if (isFinished(merged)) {
        finished = true
        setPhase('finished')
        return true
      }
      setPhase('running')
      return false
    }

    async function stream() {
      setTransport('stream')
      let received = false
      try {
        await streamEvents(runId, {
          afterSeq: lastSeq(eventsRef.current),
          signal: controller.signal,
          onEvent: (event) => {
            if (cancelled || finished) return
            received = true
            failures = 0
            setRetryAttempt(0)
            if (accept([event])) controller.abort() // nothing more to read
          },
        })
        if (cancelled || finished) return
        if (!received) setPhase(eventsRef.current.length ? 'running' : 'loading')
        throw new Error('Stream ended before the run finished')
      } catch (e) {
        if (cancelled || finished) return
        const delay = delays[failures]
        if (received && !(e instanceof StreamUnavailableError) && delay !== undefined) {
          failures += 1
          setRetryAttempt(failures)
          timer = setTimeout(() => void stream(), delay) // reconnect with Last-Event-ID
          return
        }
        failures = 0
        setRetryAttempt(0)
        void poll()
      }
    }

    async function poll() {
      setTransport('polling')
      try {
        const page = await getEvents(runId, lastSeq(eventsRef.current), { signal: controller.signal })
        if (cancelled) return
        failures = 0
        setRetryAttempt(0)
        if (accept(page)) return
        timer = setTimeout(() => void poll(), pollMs)
      } catch (e) {
        if (cancelled) return
        const delay = delays[failures]
        if (delay !== undefined && isRetryable(e)) {
          failures += 1
          setRetryAttempt(failures)
          timer = setTimeout(() => void poll(), delay)
          return
        }
        setRetryAttempt(0)
        setError(e)
        setPhase('error')
      }
    }

    void (streaming ? stream() : poll())

    return () => {
      cancelled = true
      controller.abort()
      clearTimeout(timer)
    }
  }, [runId, pollMs, delaysKey, streaming, attempt])

  const retry = useCallback(() => {
    setError(null)
    setPhase(eventsRef.current.length ? 'running' : 'loading')
    setAttempt((n) => n + 1)
  }, [])

  return { events, phase, transport, error, retryAttempt, retry }
}
