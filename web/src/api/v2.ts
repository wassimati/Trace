/**
 * v2 API client: sign-in, organizations and members (TEN-01, TEN-02, TEN-03). Owner: Aya 1.
 *
 * The v2 API authenticates with the HttpOnly `trace_session` cookie set after the OIDC login;
 * the browser never sees a token. Every write sends the CSRF header `X-TRACE-CSRF: 1`.
 *
 * There is no silent mock for identity: in mock mode every call fails with 503 DISABLED, and in
 * api mode a failure is always the real server's answer. The only sample data is practice mode
 * (./practice.ts), which the visitor starts on purpose and the screens always label.
 */
import { ApiRequestError } from './client'
import { getDataMode } from './mode'
import { isPractice, practiceApi } from './practice'
import type {
  ApiError,
  ImportValidationReport,
  ImportView,
  JobView,
  Me,
  MembershipUpsert,
  MembershipView,
  NetworkEntity,
  NetworkRecord,
  Organization,
  SnapshotSummary,
} from './types'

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

export async function getMe(opts: { signal?: AbortSignal } = {}): Promise<Me> {
  if (isPractice()) return practiceApi.me()
  return v2<Me>('/me', { signal: opts.signal })
}

export async function listOrgs(opts: { signal?: AbortSignal } = {}): Promise<Organization[]> {
  if (isPractice()) return practiceApi.orgs()
  return (await v2<Page<Organization>>('/orgs', { signal: opts.signal })).items
}

export async function createOrg(name: string): Promise<Organization> {
  if (isPractice()) return practiceApi.createOrg(name)
  return v2<Organization>('/orgs', { method: 'POST', body: JSON.stringify({ name }) })
}

export async function listMembers(orgId: string, opts: { signal?: AbortSignal } = {}): Promise<MembershipView[]> {
  if (isPractice()) return practiceApi.members(orgId)
  return (await v2<Page<MembershipView>>(`/orgs/${encodeURIComponent(orgId)}/memberships`, { signal: opts.signal }))
    .items
}

export async function putMember(orgId: string, body: MembershipUpsert): Promise<MembershipView> {
  if (isPractice()) return practiceApi.putMember(orgId, body)
  return v2<MembershipView>(`/orgs/${encodeURIComponent(orgId)}/memberships/${encodeURIComponent(body.user_id)}`, {
    method: 'PUT',
    body: JSON.stringify(body),
  })
}

export async function logout(): Promise<void> {
  if (isPractice()) return practiceApi.logout()
  return v2<void>('/auth/logout', { method: 'POST' })
}

// ---- Network records (TEN-04) ----------------------------------------------------------

const net = (orgId: string, entity: NetworkEntity, id?: string) =>
  `/orgs/${encodeURIComponent(orgId)}/network/${entity}${id ? `/${encodeURIComponent(id)}` : ''}`

export async function listNetwork(
  orgId: string,
  entity: NetworkEntity,
  opts: { signal?: AbortSignal } = {},
): Promise<NetworkRecord[]> {
  if (isPractice()) return practiceApi.listNetwork(orgId, entity)
  const out: NetworkRecord[] = []
  let cursor: string | null | undefined
  do {
    const q = `?limit=500${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''}`
    const page = await v2<Page<NetworkRecord>>(net(orgId, entity) + q, { signal: opts.signal })
    out.push(...page.items)
    cursor = page.next_cursor
  } while (cursor)
  return out
}

export async function createNetwork(
  orgId: string,
  entity: NetworkEntity,
  id: string,
  data: Record<string, unknown>,
): Promise<NetworkRecord> {
  if (isPractice()) return practiceApi.createNetwork(orgId, entity, id, data)
  return v2<NetworkRecord>(net(orgId, entity), {
    method: 'POST',
    body: JSON.stringify({ id, entity, data, version: 1 }),
  })
}

/** Replace with the version you read; a changed record fails with 412. */
export async function replaceNetwork(
  orgId: string,
  entity: NetworkEntity,
  id: string,
  data: Record<string, unknown>,
  version: number,
): Promise<NetworkRecord> {
  if (isPractice()) return practiceApi.replaceNetwork(orgId, entity, id, data, version)
  return v2<NetworkRecord>(net(orgId, entity, id), {
    method: 'PUT',
    body: JSON.stringify({ id, entity, data, version }),
    headers: { 'If-Match': String(version) },
  })
}

export async function deleteNetwork(orgId: string, entity: NetworkEntity, id: string, version: number): Promise<void> {
  if (isPractice()) return practiceApi.deleteNetwork(orgId, entity, id, version)
  return v2<void>(net(orgId, entity, id), { method: 'DELETE', headers: { 'If-Match': String(version) } })
}

// ---- Imports and snapshots (TEN-05, TEN-06) ---------------------------------------------

const orgPath = (orgId: string, rest: string) => `/orgs/${encodeURIComponent(orgId)}/${rest}`

/** Uploads a file: JSON = the whole network, CSV = one kind of record (`entity`). */
export async function uploadImport(orgId: string, file: File, entity?: NetworkEntity): Promise<ImportView> {
  const csv = file.name.toLowerCase().endsWith('.csv')
  return v2<ImportView>(orgPath(orgId, `imports${csv && entity ? `?entity=${entity}` : ''}`), {
    method: 'POST',
    body: await file.text(),
    headers: { 'Content-Type': csv ? 'text/csv' : 'application/json' },
  })
}

export function getJob(orgId: string, jobId: string, opts: { signal?: AbortSignal } = {}): Promise<JobView> {
  return v2<JobView>(orgPath(orgId, `jobs/${encodeURIComponent(jobId)}`), { signal: opts.signal })
}

export function getImportReport(orgId: string, importId: string): Promise<ImportValidationReport> {
  return v2<ImportValidationReport>(orgPath(orgId, `imports/${encodeURIComponent(importId)}/report`))
}

const TERMINAL = new Set(['succeeded', 'failed', 'cancelled'])

/** Waits for the validation job, then returns its report (a failed job throws its reason). */
export async function waitForImport(orgId: string, view: ImportView, pollMs = 1000, maxPolls = 120) {
  let job = view.job
  for (let i = 0; !TERMINAL.has(job.status) && i < maxPolls; i++) {
    await new Promise((r) => setTimeout(r, pollMs))
    job = await getJob(orgId, view.import_id)
  }
  if (!TERMINAL.has(job.status)) throw new ApiRequestError(0, 'TIMEOUT', 'The check is taking too long. Try again later.')
  return getImportReport(orgId, view.import_id)
}

export async function listSnapshots(orgId: string, opts: { signal?: AbortSignal } = {}): Promise<SnapshotSummary[]> {
  if (isPractice()) return practiceApi.listSnapshots(orgId)
  return (await v2<Page<SnapshotSummary>>(orgPath(orgId, 'snapshots?limit=50'), { signal: opts.signal })).items
}

export async function activateSnapshot(orgId: string, snapshotUuid: string): Promise<SnapshotSummary> {
  if (isPractice()) return practiceApi.activateSnapshot(orgId, snapshotUuid)
  return v2<SnapshotSummary>(orgPath(orgId, `snapshots/${encodeURIComponent(snapshotUuid)}/activate`), {
    method: 'POST',
  })
}
