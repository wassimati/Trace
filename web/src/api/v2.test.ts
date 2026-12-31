import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiRequestError } from './client'
import { askCopilot, createOrg, evaluateMyPlan, getAttribution, getMe, getWhyNot, intakeIncident, logout, putMember } from './v2'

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

describe('v2 client: explanations and AI (AI-10, AI-11, AI-12, AI-14)', () => {
  const ORG = 'o-1'
  it('reads why-not and attribution under the analysis, with ids escaped', async () => {
    const fetch = vi.fn(async () => json({}))
    vi.stubGlobal('fetch', fetch)
    await getWhyNot(ORG, 'an 1', 'P/2')
    await getAttribution(ORG, 'an-1', 'P-1')
    expect(fetch.mock.calls.map((c) => (c as unknown[])[0])).toEqual([
      '/api/v2/orgs/o-1/analyses/an%201/why-not/P%2F2',
      '/api/v2/orgs/o-1/analyses/an-1/attribution/P-1',
    ])
  })

  it('posts my plan as an OPERATOR plan and a copilot question with the CSRF header', async () => {
    const fetch = vi.fn<(u: string, i?: RequestInit) => Promise<Response>>(async () => json({}))
    vi.stubGlobal('fetch', fetch)
    await evaluateMyPlan(ORG, 'an-1', [{ type: 'HOLD_DEPARTURE', leg_id: 'L-1', minutes: 15 }])
    await askCopilot(ORG, 'an-1', 'why?')
    const [myPlan, copilot] = fetch.mock.calls
    expect(myPlan![0]).toBe('/api/v2/orgs/o-1/analyses/an-1/my-plan')
    expect(JSON.parse(myPlan![1]!.body as string)).toMatchObject({ source: 'OPERATOR', actions: [{ type: 'HOLD_DEPARTURE' }] })
    expect(copilot![0]).toBe('/api/v2/orgs/o-1/copilot/messages')
    expect(copilot![1]!.headers).toMatchObject({ 'X-TRACE-CSRF': '1' })
  })

  it('intake gives back a draft, or the question on 422 CLARIFICATION_NEEDED; other errors still throw', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ kind: 'VEHICLE_BREAKDOWN', subject_id: 'T-1' })))
    expect(await intakeIncident(ORG, 'x', 'snap')).toMatchObject({ kind: 'draft', draft: { subject_id: 'T-1' } })

    const clarify = { code: 'CLARIFICATION_NEEDED', message: 'm', details: { question: 'Which?', candidate_ids: ['T-1'] } }
    vi.stubGlobal('fetch', vi.fn(async () => json({ error: clarify }, 422)))
    expect(await intakeIncident(ORG, 'x', 'snap')).toEqual({
      kind: 'clarify',
      source: 'unknown', // the server named no source: never assumed to be the model
      request: { question: 'Which?', missing_fields: [], candidate_ids: ['T-1'] },
    })
    const fromModel = { ...clarify, details: { ...clarify.details, answer_source: 'live_model' } }
    vi.stubGlobal('fetch', vi.fn(async () => json({ error: fromModel }, 422)))
    expect(await intakeIncident(ORG, 'x', 'snap')).toMatchObject({ kind: 'clarify', source: 'live_model' })
    const bogus = { ...clarify, details: { ...clarify.details, answer_source: 'magic' } }
    vi.stubGlobal('fetch', vi.fn(async () => json({ error: bogus }, 422)))
    expect(await intakeIncident(ORG, 'x', 'snap')).toMatchObject({ source: 'unknown' })

    vi.stubGlobal('fetch', vi.fn(async () => json({ error: { code: 'AI_DISABLED', message: 'off' } }, 503)))
    await expect(intakeIncident(ORG, 'x', 'snap')).rejects.toMatchObject({ status: 503 })
  })
})
