/**
 * Typed API client. Owner: Aya 1 — FE-02.
 *
 * The single entry point for server data: screens call these functions and never import
 * src/mocks directly. In mock mode (VITE_TRACE_DATA_MODE=mock) the same functions return the
 * labelled fixtures, so screens run one code path for fixtures and the real API.
 *
 * Every call except health and session creation sends X-Trace-Session; a session is created
 * on first use. Run events arrive by fetch-based SSE (`streamEvents`) or by polling `after_seq`
 * (`getEvents`, the fallback that must always work); merge them with `mergeEvents` from ./events.
 */
import type { mockApi as MockApi } from '@/mocks/mockApi'
import { getSessionId, setSessionId } from '@/state/session'
import { getDataMode } from './mode'
import { SseParser } from './sse'
import type {
  ApiError,
  Incident,
  ScenarioSummary,
  CreateRunRequest,
  HealthResponse,
  RunAccepted,
  RunEvent,
  RunMode,
  RunView,
  ScenarioDetail,
  SessionCreated,
  WorldGraph,
} from './types'

export class ApiRequestError extends Error {
  readonly status: number
  readonly code: string
  readonly details: Record<string, unknown>

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message)
    this.name = 'ApiRequestError'
    this.status = status
    this.code = code
    this.details = details
  }
}

const isMock = () => getDataMode() === 'mock'

/**
 * Runs a mock handler with the same error semantics as the real API. The mock module is
 * loaded lazily, so fixtures are split out of the main bundle and never fetched in api mode.
 */
async function fromMock<T>(handler: (api: typeof MockApi) => T): Promise<T> {
  // Constant-folded in production builds, so the mock module and fixtures are never bundled.
  if (import.meta.env.PROD) throw new Error('Mock mode is not available in a production build')
  const { mockApi, MockNotFound } = await import('@/mocks/mockApi')
  try {
    return handler(mockApi)
  } catch (e) {
    if (e instanceof MockNotFound) throw new ApiRequestError(404, 'NOT_FOUND', e.message)
    throw e
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res: Response
  try {
    res = await fetch(`/api${path}`, {
      ...init,
      headers: {
        Accept: 'application/json',
        ...(init.body ? { 'Content-Type': 'application/json' } : {}),
        ...init.headers,
      },
    })
  } catch (e) {
    // A request the caller cancelled is not a backend failure: let the abort through.
    if (init.signal?.aborted) throw e
    throw new ApiRequestError(0, 'NETWORK_ERROR', 'Backend unreachable')
  }
  const body: unknown = await res.json().catch(() => null)
  if (!res.ok) {
    const err = (body as ApiError | null)?.error
    throw new ApiRequestError(
      res.status,
      err?.code ?? 'HTTP_ERROR',
      err?.message ?? `HTTP ${res.status}`,
      (err?.details as Record<string, unknown> | undefined) ?? {},
    )
  }
  return body as T
}

// ---- Sessions ---------------------------------------------------------------------------

let pendingSession: Promise<string> | null = null

export async function createSession(): Promise<SessionCreated> {
  const created = isMock()
    ? await fromMock((m) => m.createSession())
    : await request<SessionCreated>('/sessions', { method: 'POST' })
  setSessionId(created.session_id)
  return created
}

/** Returns the current session id, creating one session at most once concurrently. */
export async function ensureSession(): Promise<string> {
  const existing = getSessionId()
  if (existing) return existing
  pendingSession ??= createSession()
    .then((s) => s.session_id)
    .finally(() => {
      pendingSession = null
    })
  return pendingSession
}

async function sessionRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const sessionId = await ensureSession()
  return request<T>(path, { ...init, headers: { ...init.headers, 'X-Trace-Session': sessionId } })
}

// ---- Routes -----------------------------------------------------------------------------

export function getHealth(): Promise<HealthResponse> {
  if (isMock()) return fromMock((m) => m.health())
  return request<HealthResponse>('/health')
}

export interface CreateRunOptions {
  /** Defaults to DETERMINISTIC, the server default; HYBRID also asks the LLM for plans. */
  mode?: RunMode
  idempotencyKey?: string
}

/** Starts a run from free-text incident input. Returns 202 {run_id, status}. */
export async function createRun(incidentText: string, options: CreateRunOptions = {}): Promise<RunAccepted> {
  const body: CreateRunRequest = { incident_text: incidentText, mode: options.mode ?? 'DETERMINISTIC' }
  if (options.idempotencyKey) body.idempotency_key = options.idempotencyKey
  if (isMock()) {
    await ensureSession()
    return fromMock((m) => m.createRun(body))
  }
  return sessionRequest<RunAccepted>('/runs', { method: 'POST', body: JSON.stringify(body) })
}

/** Abort a request whose answer is no longer wanted (unmount, superseded query). */
export interface RequestOptions {
  signal?: AbortSignal
}

export async function getRun(runId: string, { signal }: RequestOptions = {}): Promise<RunView> {
  if (isMock()) return fromMock((m) => m.getRun(runId))
  return sessionRequest<RunView>(`/runs/${encodeURIComponent(runId)}`, { signal })
}

/** Events with seq > afterSeq, in order. Poll with the last seen seq. */
export async function getEvents(runId: string, afterSeq = 0, { signal }: RequestOptions = {}): Promise<RunEvent[]> {
  if (isMock()) return fromMock((m) => m.getEvents(runId, afterSeq))
  return sessionRequest<RunEvent[]>(`/runs/${encodeURIComponent(runId)}/events?after_seq=${afterSeq}`, { signal })
}

/** Dependency graph of the session's world (nodes and typed edges), for the network view. */
export async function getWorldGraph(): Promise<WorldGraph> {
  if (isMock()) return fromMock((m) => m.worldGraph())
  return sessionRequest<WorldGraph>('/world/graph')
}

export async function getScenario(runId: string, scenarioId: string): Promise<ScenarioDetail> {
  if (isMock()) return fromMock((m) => m.getScenario(runId, scenarioId))
  return sessionRequest<ScenarioDetail>(
    `/runs/${encodeURIComponent(runId)}/scenarios/${encodeURIComponent(scenarioId)}`,
  )
}

// ---- Live run events (FE-02b) -------------------------------------------------------------

/**
 * Streaming cannot be used for this run: mock mode, the endpoint answers an error (e.g. 501
 * while planned) or something other than `text/event-stream`. Callers fall back to polling,
 * which reports real errors such as NOT_FOUND.
 */
export class StreamUnavailableError extends Error {
  readonly code: string

  constructor(code: string, message: string) {
    super(message)
    this.name = 'StreamUnavailableError'
    this.code = code
  }
}

export interface StreamEventsOptions {
  /** Last seq already received; sent as `Last-Event-ID` so the server replays only later events. */
  afterSeq?: number
  signal?: AbortSignal
  onEvent: (event: RunEvent) => void
}

function isRunEvent(value: unknown): value is RunEvent {
  const v = value as Partial<RunEvent> | null
  return typeof v === 'object' && v !== null && typeof v.seq === 'number' && typeof v.run_id === 'string'
}

/**
 * Fetch-based SSE on `GET /runs/{id}/events` with `Accept: text/event-stream` (native
 * EventSource cannot send X-Trace-Session). Calls `onEvent` for every RunEvent and resolves when
 * the server ends the stream (after a terminal status). Rejects with StreamUnavailableError when
 * streaming cannot start, with NETWORK_ERROR if the connection fails or drops.
 */
export async function streamEvents(runId: string, options: StreamEventsOptions): Promise<void> {
  const { afterSeq = 0, signal, onEvent } = options
  if (isMock()) throw new StreamUnavailableError('MOCK_MODE', 'Mock mode serves run events by polling')
  const sessionId = await ensureSession()
  const headers: Record<string, string> = { Accept: 'text/event-stream', 'X-Trace-Session': sessionId }
  if (afterSeq > 0) headers['Last-Event-ID'] = String(afterSeq)

  let res: Response
  try {
    res = await fetch(`/api/runs/${encodeURIComponent(runId)}/events`, { headers, signal })
  } catch (e) {
    if (signal?.aborted) throw e
    throw new ApiRequestError(0, 'NETWORK_ERROR', 'Backend unreachable')
  }
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as ApiError | null
    throw new StreamUnavailableError(body?.error?.code ?? 'HTTP_ERROR', body?.error?.message ?? `HTTP ${res.status}`)
  }
  if (!res.headers.get('Content-Type')?.includes('text/event-stream') || !res.body) {
    throw new StreamUnavailableError('NOT_EVENT_STREAM', 'The server did not answer with an event stream')
  }

  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader()
  const parser = new SseParser()
  try {
    for (;;) {
      const { value, done } = await reader.read()
      if (done) return
      for (const message of parser.feed(value)) {
        let data: unknown
        try {
          data = JSON.parse(message.data)
        } catch {
          continue // not a RunEvent frame
        }
        if (isRunEvent(data)) onEvent(data)
      }
    }
  } catch (e) {
    if (signal?.aborted) throw e
    throw new ApiRequestError(0, 'NETWORK_ERROR', 'Event stream interrupted')
  } finally {
    reader.releaseLock()
  }
}

// ---- Overview demo story ------------------------------------------------------------------

/** The T-07 story told on the Overview: the incident, the no-action baseline, the recommendation. */
export interface DemoStory {
  incident: Incident
  baseline: ScenarioSummary
  recommended: ScenarioSummary
}

/**
 * The Overview's demo numbers. Mock mode only: read from the completed T-07 fixture run (every
 * value carries origin FIXTURE). The contract has no endpoint for a reference run, so in api mode
 * (and in every production build) this returns null and the Overview tells the story without
 * numbers until a real ENGINE run provides them.
 */
export async function getDemoStory(): Promise<DemoStory | null> {
  if (!isMock()) return null
  const run = await fromMock((m) => m.demoRun())
  const recommended = run.candidates.find((s) => s.scenario_id === run.recommendation?.scenario_id)
  if (!run.incident || !run.baseline || !recommended) return null
  return { incident: run.incident, baseline: run.baseline, recommended }
}
