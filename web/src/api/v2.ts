/**
 * v2 API client: sign-in, organizations and members (TEN-01, TEN-02, TEN-03). Owner: Aya 1.
 *
 * The v2 API authenticates with the HttpOnly `trace_session` cookie set after the OIDC login;
 * the browser never sees a token. Every write sends the CSRF header `X-TRACE-CSRF: 1`.
 *
 * There is no mock for identity: in mock mode every call fails with 503 DISABLED, so a screen
 * can never show a made-up user or organization. In api mode a failure is always the real
 * server's answer; nothing falls back to fixtures.
 */
import { ApiRequestError } from './client'
import { getDataMode } from './mode'
import type { ApiError, Me, MembershipUpsert, MembershipView, Organization } from './types'

/** Full-page navigation target: the backend redirects to the login provider. */
export const LOGIN_URL = '/api/v2/auth/login'

interface Page<T> {
  items: T[]
  next_cursor?: string | null
}

async function v2<T>(path: string, init: RequestInit = {}): Promise<T> {
  if (getDataMode() === 'mock') {
    throw new ApiRequestError(503, 'DISABLED', 'Sign-in needs the real API: mock mode has no users or organizations')
  }
  const write = init.method !== undefined && init.method !== 'GET'
  let res: Response
  try {
    res = await fetch(`/api/v2${path}`, {
      ...init,
      credentials: 'same-origin',
      headers: {
        Accept: 'application/json',
        ...(init.body ? { 'Content-Type': 'application/json' } : {}),
        ...(write ? { 'X-TRACE-CSRF': '1' } : {}),
        ...init.headers,
      },
    })
  } catch (e) {
    if (init.signal?.aborted) throw e
    throw new ApiRequestError(0, 'NETWORK_ERROR', 'Backend unreachable')
  }
  if (res.status === 204) return undefined as T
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

export function getMe(opts: { signal?: AbortSignal } = {}): Promise<Me> {
  return v2<Me>('/me', { signal: opts.signal })
}

export async function listOrgs(opts: { signal?: AbortSignal } = {}): Promise<Organization[]> {
  return (await v2<Page<Organization>>('/orgs', { signal: opts.signal })).items
}

export function createOrg(name: string): Promise<Organization> {
  return v2<Organization>('/orgs', { method: 'POST', body: JSON.stringify({ name }) })
}

export async function listMembers(orgId: string, opts: { signal?: AbortSignal } = {}): Promise<MembershipView[]> {
  return (await v2<Page<MembershipView>>(`/orgs/${encodeURIComponent(orgId)}/memberships`, { signal: opts.signal }))
    .items
}

export function putMember(orgId: string, body: MembershipUpsert): Promise<MembershipView> {
  return v2<MembershipView>(`/orgs/${encodeURIComponent(orgId)}/memberships/${encodeURIComponent(body.user_id)}`, {
    method: 'PUT',
    body: JSON.stringify(body),
  })
}

export function logout(): Promise<void> {
  return v2<void>('/auth/logout', { method: 'POST' })
}
