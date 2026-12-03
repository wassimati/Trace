/**
 * Minimal typed API client — foundation only.
 * Owner: Aya 1 (FE-02) extends it: session header (X-Trace-Session), runs, fetch-based SSE
 * or polling with event de-duplication on (run_id, seq).
 */
import healthFixture from '@/mocks/fixtures/health.json'
import { dataMode } from './mode'
import type { ApiError, HealthResponse } from './types'

export class ApiRequestError extends Error {
  readonly status: number
  readonly code: string
  readonly details: Record<string, unknown>

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message)
    this.status = status
    this.code = code
    this.details = details
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(`/api${path}`, {
      ...init,
      headers: { Accept: 'application/json', ...init?.headers },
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

export function getHealth(): Promise<HealthResponse> {
  if (dataMode === 'mock') return Promise.resolve(healthFixture as HealthResponse)
  return request<HealthResponse>('/health')
}
