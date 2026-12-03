/**
 * Typed API client. Owner: Aya 1 — FE-02.
 *
 * The single entry point for server data: screens call these functions and never import
 * src/mocks directly. In mock mode (VITE_TRACE_DATA_MODE=mock) the same functions return the
 * labelled fixtures, so screens run one code path for fixtures and the real API.
 *
 * Every call except health and session creation sends X-Trace-Session; a session is created
 * on first use. Run events are fetched by polling `after_seq` (fetch-SSE can come later);
 * merge pages with `mergeEvents` from ./events.
 */
import type { mockApi as MockApi } from '@/mocks/mockApi'
import { getSessionId, setSessionId } from '@/state/session'
import { getDataMode } from './mode'
import type {
  ApiError,
  CreateRunRequest,
  HealthResponse,
  RunAccepted,
  RunEvent,
  RunMode,
  RunView,
  ScenarioDetail,
  SessionCreated,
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
  } catch {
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

export async function getRun(runId: string): Promise<RunView> {
  if (isMock()) return fromMock((m) => m.getRun(runId))
  return sessionRequest<RunView>(`/runs/${encodeURIComponent(runId)}`)
}

/** Events with seq > afterSeq, in order. Poll with the last seen seq. */
export async function getEvents(runId: string, afterSeq = 0): Promise<RunEvent[]> {
  if (isMock()) return fromMock((m) => m.getEvents(runId, afterSeq))
  return sessionRequest<RunEvent[]>(`/runs/${encodeURIComponent(runId)}/events?after_seq=${afterSeq}`)
}

export async function getScenario(runId: string, scenarioId: string): Promise<ScenarioDetail> {
  if (isMock()) return fromMock((m) => m.getScenario(runId, scenarioId))
  return sessionRequest<ScenarioDetail>(
    `/runs/${encodeURIComponent(runId)}/scenarios/${encodeURIComponent(scenarioId)}`,
  )
}
