import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiRequestError } from './client'
import { createOrg, getMe, logout, putMember } from './v2'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

beforeEach(() => vi.stubEnv('VITE_TRACE_DATA_MODE', 'api'))
afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('v2 client (TEN-01)', () => {
  it('never invents a user in mock mode: it fails with 503 and does not call the network', async () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'mock')
    const fetch = vi.fn()
    vi.stubGlobal('fetch', fetch)
    await expect(getMe()).rejects.toMatchObject({ status: 503, code: 'DISABLED' })
    expect(fetch).not.toHaveBeenCalled()
  })

  it('in api mode, a failure is the real server answer, never a fallback', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ error: { code: 'UNAUTHORIZED', message: 'no session' } }, 401)))
    const err = await getMe().catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiRequestError)
    expect(err).toMatchObject({ status: 401, code: 'UNAUTHORIZED', message: 'no session' })
  })

  it('reads with the session cookie and no CSRF header; writes add the CSRF header', async () => {
    const fetch = vi.fn(async (url: string, init?: RequestInit) => {
      void url
      void init
      return json({ org_id: 'o1', name: 'Acme', created_at: '2026-12-05T00:00:00Z' }, 201)
    })
    vi.stubGlobal('fetch', fetch)
    await getMe()
    const [readUrl, read] = fetch.mock.calls[0]!
    expect(readUrl).toBe('/api/v2/me')
    expect(read?.credentials).toBe('same-origin')
    expect(read?.headers).not.toHaveProperty('X-TRACE-CSRF')

    await createOrg('Acme')
    const [, write] = fetch.mock.calls[1]!
    expect(write?.method).toBe('POST')
    expect(write?.headers).toMatchObject({ 'X-TRACE-CSRF': '1', 'Content-Type': 'application/json' })
    expect(JSON.parse(write?.body as string)).toEqual({ name: 'Acme' })
  })

  it('puts a membership at the user path and treats logout 204 as success', async () => {
    const fetch = vi.fn(async (url: string) =>
      url.endsWith('/logout') ? new Response(null, { status: 204 }) : json({ user_id: 'u2' }),
    )
    vi.stubGlobal('fetch', fetch)
    await putMember('o1', { user_id: 'u2', permissions: ['org:read'] })
    expect(fetch.mock.calls[0]![0]).toBe('/api/v2/orgs/o1/memberships/u2')
    await expect(logout()).resolves.toBeUndefined()
  })
})
