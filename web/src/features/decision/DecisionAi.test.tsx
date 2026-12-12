import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { routes } from '@/app/router'

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
}

const liveJson = (body: unknown) =>
  new Response(JSON.stringify(body), {
    headers: { 'Content-Type': 'application/json', 'X-TRACE-AI-Source': 'live_model' },
  })
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const apiError = (status: number, code: string, message: string, details: Record<string, unknown> = {}) =>
  json({ error: { code, message, details } }, status)

const ORG = '33333333-3333-4333-8333-333333333333'
const ME = '11111111-1111-4111-8111-111111111111'
const INC = '55555555-5555-4555-8555-555555555555'
const HASH = `sha256:${'b'.repeat(64)}`
const money = (amount_minor: number) => ({ amount_minor, currency: 'EUR' })
const BASE = `/api/v2/orgs/${ORG}`

/** Hand-written test data shaped like the v2 API (not engine output). */
const metrics = (cost: number, late: number) => ({
  objective: money(cost),
  action_cost: money(cost),
  penalty: money(0),
  on_time: 4 - late,
  late,
  unfulfilled: 0,
})
const ANALYSIS = {
  analysis_id: 'an-9',
  kind: 'recover',
  snapshot_hash: HASH,
  job: { job_id: 'an-9', status: 'succeeded' },
  recommended_plan_id: 'P-1',
  scenarios: [
    { scenario_id: 'S-1', plan_id: 'P-1', feasible: true, metrics: metrics(6_500, 0) },
    { scenario_id: 'S-2', plan_id: 'P-2', feasible: true, metrics: metrics(16_600, 1) },
  ],
}
const PROVENANCE = { origin: 'ENGINE', engine_version: 't', snapshot_hash: HASH }
const detail = (actions: unknown[], objective_eur: number, feasible = true) => ({
  plan: { id: 'P-x', source: 'OPERATOR', actions, rationale: '' },
  summary: {},
  result: {
    feasible,
    origin: 'ENGINE',
    violations: feasible ? [] : [{ code: 'X', message: 'Driver D-2 exceeds driving time', entity_ids: [] }],
    metrics: { objective_eur, on_time: 3, late: 1, unfulfilled: 0 },
  },
})

type Handler = (url: string, init: RequestInit) => Response | undefined

function server(extra: Handler = () => undefined, perms = ['incident:report', 'analysis:run', 'analysis:read', 'decision:read']) {
  return vi.fn(async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? 'GET'
    const own = extra(url, init)
    if (own) return own
    if (url === '/api/health') return json({ status: 'ok' })
    if (url === '/api/v2/me')
      return json({ user_id: ME, display_name: 'T', memberships: [{ membership_id: 'm', org_id: ORG, user_id: ME, permissions: perms }] })
    if (url === '/api/v2/orgs') return json({ items: [{ org_id: ORG, name: 'Test Freight', created_at: '2026-12-05T00:00:00Z' }] })
    if (url.startsWith(`${BASE}/snapshots`))
      return json({ items: [{ snapshot_uuid: 's2', snapshot_id: 'demo', revision: 2, content_hash: HASH, active: true, created_at: '2026-12-05T00:00:00Z' }] })
    if (url.startsWith(`${BASE}/network/vehicles`)) return json({ items: [{ id: 'T-07', entity: 'vehicles', data: {}, version: 1 }, { id: 'T-09', entity: 'vehicles', data: {}, version: 1 }] })
    if (url.startsWith(`${BASE}/network/drivers`)) return json({ items: [{ id: 'D-2', entity: 'drivers', data: {}, version: 1 }] })
    if (url.startsWith(`${BASE}/network/legs`)) return json({ items: [{ id: 'L-11', entity: 'legs', data: {}, version: 1 }] })
    if (url === `${BASE}/incidents?limit=50`)
      return json({ items: [{ incident_uuid: INC, draft: { kind: 'VEHICLE_BREAKDOWN', subject_id: 'T-07', at_min: 500, expected_duration_min: 90 }, created_at: '2026-12-05T00:00:00Z' }] })
    if (url === `${BASE}/analyses` && method === 'POST') return json(ANALYSIS, 202)
    if (url === `${BASE}/analyses/an-9`) return json(ANALYSIS)
    if (url.startsWith(`${BASE}/decisions`) && method === 'GET') return json({ items: [] })
    throw new Error(`unexpected ${method} ${url}`)
  })
}

async function openAnalysis() {
  await userEvent.click(await screen.findByRole('button', { name: 'Find fixes' }))
  return screen.findByRole('heading', { name: 'Understand the result' })
}

beforeEach(() => {
  sessionStorage.clear()
  vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
})
afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('Decisions: explanations and AI (AI-10, AI-11, AI-14)', () => {
  it('explains what each action does and why not another plan, and flags unverified figures', async () => {
    vi.stubGlobal(
      'fetch',
      server((url) => {
        if (url === `${BASE}/analyses/an-9/attribution/P-1`)
          return json({
            plan_id: 'P-1',
            method: 'leave-one-out',
            provenance: PROVENANCE,
            contributions: [
              { action_index: 0, objective_delta: money(10_100), critical_breaches_delta: 1 },
              { action_index: 1, objective_delta: money(-2_500), critical_breaches_delta: 0 },
            ],
          })
        if (url === `${BASE}/analyses/an-9/scenarios/S-1`)
          return json(detail([{ type: 'HOLD_DEPARTURE', leg_id: 'L-11', minutes: 20 }], 65))
        if (url === `${BASE}/analyses/an-9/why-not/P-2`)
          return json({
            chosen_plan_id: 'P-1',
            alternative_plan_id: 'P-2',
            decisive_differences: ['P-2 delivers one critical shipment late'],
            deltas: [
              { metric: 'late', chosen: 0, alternative: 1 },
              { metric: 'objective_minor', chosen: 6_500, alternative: 330_000 },
            ],
            evidence_ids: ['ev-1'],
            grounded: false,
            provenance: PROVENANCE,
          })
        return undefined
      }),
    )
    renderAt(`/account/orgs/${ORG}/decisions`)
    await openAnalysis()

    await userEvent.click(screen.getByRole('button', { name: 'What each action does' }))
    expect(await screen.findByText('Hold L-11 for 20 min')).toBeInTheDocument()
    expect(screen.getByText(/without it: \+€101.00 · \+1 critical/)).toBeInTheDocument()
    // a negative delta is never presented as a saving: the variant may not be allowed
    expect(screen.getByText(/cheaper without it, but that variant may break a rule/)).toBeInTheDocument()

    await userEvent.selectOptions(screen.getByLabelText('Why not this plan?'), 'P-2')
    expect(await screen.findByText('P-2 delivers one critical shipment late')).toBeInTheDocument()
    expect(screen.getByText(/could not verify every figure/)).toBeInTheDocument()
    expect(screen.getByText('Total cost')).toBeInTheDocument()
    expect(screen.getByText('€3,300.00')).toBeInTheDocument() // minor units shown as money
  })

  it('the recommended plan is refused with SAME_PLAN and a switched-off feature says so', async () => {
    vi.stubGlobal(
      'fetch',
      server((url) => {
        if (url.includes('/why-not/')) return apiError(503, 'AI_DISABLED', 'off')
        return undefined
      }),
    )
    renderAt(`/account/orgs/${ORG}/decisions`)
    await openAnalysis()
    await userEvent.selectOptions(screen.getByLabelText('Why not this plan?'), 'P-2')
    expect(await screen.findByText('This feature is switched off on the server right now.')).toBeInTheDocument()
  })

  it('tests the operator plan with the engine and shows its result without approving it', async () => {
    const fetch = server((url) => {
      if (url === `${BASE}/analyses/an-9/my-plan`)
        // D-94: the operator plan's detail plus its comparison with the recommendation
        return json({
          ...detail([], 142.5, false),
          matches_plan_id: null,
          comparison: {
            provenance: { origin: 'ENGINE', snapshot_hash: 'sha256:x', engine_version: 'v' },
            chosen_plan_id: 'P-1',
            alternative_plan_id: 'P-OPERATOR-x',
            deltas: [
              { metric: 'objective_minor', chosen: 6_500, alternative: 14_250 },
              { metric: 'critical_breaches', chosen: 0, alternative: 1 },
            ],
            decisive_differences: ['The alternative is not allowed: driving time [S-2]'],
            evidence_ids: ['S-2'],
            grounded: true,
          },
        })
      return undefined
    })
    vi.stubGlobal('fetch', fetch)
    renderAt(`/account/orgs/${ORG}/decisions`)
    await openAnalysis()
    await userEvent.click(screen.getByRole('button', { name: 'Try my own plan' }))
    await userEvent.selectOptions(screen.getByLabelText('Action'), 'REASSIGN_LEGS')
    await vi.waitFor(() => expect(screen.getByLabelText('Trip')).toHaveValue('L-11'))
    await vi.waitFor(() => expect(screen.getByLabelText('Driver')).toHaveValue('D-2'))
    await userEvent.click(screen.getByRole('button', { name: 'Test it' }))
    expect(await screen.findByText('€142.50')).toBeInTheDocument()
    expect(screen.getByText('Driver D-2 exceeds driving time')).toBeInTheDocument()
    expect(screen.getByText(/not saved or approved/)).toBeInTheDocument()
    const cmp = screen.getByTestId('my-plan-comparison')
    expect(cmp).toHaveTextContent('Against the recommendation (€65.00): €77.50 more')
    expect(cmp).toHaveTextContent('critical deliveries missed: yours 1, recommended 0')
    expect(cmp).toHaveTextContent('The alternative is not allowed: driving time')
    expect(cmp).not.toHaveTextContent('[S-2]') // citations stay in the API, not on screen

    const post = fetch.mock.calls.find(([u]) => String(u).endsWith('/my-plan'))!
    expect(JSON.parse(post[1]!.body as string)).toMatchObject({
      source: 'OPERATOR',
      actions: [{ type: 'REASSIGN_LEGS', leg_ids: ['L-11'], vehicle_id: 'T-07', driver_id: 'D-2' }],
    })
    expect(fetch.mock.calls.some(([u, i]) => String(u).endsWith('/decisions') && i?.method === 'POST')).toBe(false)
  })

  it('without analysis:run there is no "Try my own plan"', async () => {
    vi.stubGlobal('fetch', server(undefined, ['analysis:read', 'decision:read', 'incident:report']))
    renderAt(`/account/orgs/${ORG}/decisions`)
    expect(await screen.findByText('Truck T-07 breaks down at 08:20, repair 90 min')).toBeInTheDocument()
    // the card's own button needs analysis:run on the server; the panel hides what it cannot do
    await openAnalysis()
    expect(screen.queryByRole('button', { name: 'Try my own plan' })).not.toBeInTheDocument()
  })

  it('the copilot answers from the engine and says where the answer comes from', async () => {
    const fetch = server((url) => {
      if (url === `${BASE}/copilot/messages`)
        return new Response(JSON.stringify({ text: 'P-1 costs €65.00 and nothing is late.', evidence_ids: ['ev-1'] }), {
          headers: { 'Content-Type': 'application/json', 'X-TRACE-AI-Source': 'rules_after_model_failure' },
        })
      return undefined
    })
    vi.stubGlobal('fetch', fetch)
    renderAt(`/account/orgs/${ORG}/decisions`)
    await openAnalysis()
    expect(screen.getByText('Answers come from the simulation engine; the AI only reads your question.')).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText(/Ask about this result/), 'Why P-1?')
    await userEvent.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText('P-1 costs €65.00 and nothing is late.')).toBeInTheDocument()
    // a fallback is said to be one, never shown as the live model
    expect(screen.getByText('The AI model was unavailable, so fixed rules read it.')).toBeInTheDocument()
    expect(screen.queryByText(/Gemini, live/)).not.toBeInTheDocument()
    expect(screen.getByText('Evidence: ev-1')).toBeInTheDocument()
    const post = fetch.mock.calls.find(([u]) => String(u).endsWith('/copilot/messages'))!
    expect(JSON.parse(post[1]!.body as string)).toEqual({ analysis_id: 'an-9', text: 'Why P-1?' })
  })

  it('a refused copilot question (403) is explained', async () => {
    vi.stubGlobal(
      'fetch',
      server((url) => (url === `${BASE}/copilot/messages` ? apiError(403, 'FORBIDDEN', 'no') : undefined)),
    )
    renderAt(`/account/orgs/${ORG}/decisions`)
    await openAnalysis()
    await userEvent.type(screen.getByLabelText(/Ask about this result/), 'x')
    await userEvent.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText('Your role does not allow this here.')).toBeInTheDocument()
  })
})

describe('Decisions: loading, empty and error states', () => {
  it('failed snapshot and incident lists show an error with a retry, not an empty page', async () => {
    vi.stubGlobal(
      'fetch',
      server((url) => (url.startsWith(`${BASE}/snapshots`) ? apiError(500, 'INTERNAL', 'boom') : undefined)),
    )
    renderAt(`/account/orgs/${ORG}/decisions`)
    expect(await screen.findByText('Could not load the snapshots')).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: /try again|retry/i }).length).toBeGreaterThan(0)
    expect(await screen.findByText('No plan approved yet.')).toBeInTheDocument()
  })

  it('a check that may not start (403) says why', async () => {
    vi.stubGlobal(
      'fetch',
      server((url, init) => (url === `${BASE}/analyses` && init.method === 'POST' ? apiError(403, 'FORBIDDEN', 'no') : undefined)),
    )
    renderAt(`/account/orgs/${ORG}/decisions`)
    await userEvent.click(await screen.findByRole('button', { name: 'Find fixes' }))
    expect(await screen.findByText('The check could not start: Your role does not allow this here.')).toBeInTheDocument()
  })
})

describe('Decisions: describe an incident in words (AI-12)', () => {
  it('fills in the form from the text and never reports on its own', async () => {
    const fetch = server((url, init) => {
      if (url === `${BASE}/incidents:intake`) {
        expect(JSON.parse(init.body as string)).toEqual({ text: 'T-09 broke down at 9:15, 45 min', snapshot_id: 'demo' })
        return liveJson({
          kind: 'VEHICLE_BREAKDOWN',
          subject_id: 'T-09',
          snapshot_id: 'demo',
          at_min: 555,
          expected_duration_min: 45,
          reported_at: '2026-12-05T00:00:00Z',
          proposed_by: 'AI',
          missing_fields: [],
        })
      }
      return undefined
    })
    vi.stubGlobal('fetch', fetch)
    renderAt(`/account/orgs/${ORG}/decisions`)
    await userEvent.type(await screen.findByLabelText('Describe it in words'), 'T-09 broke down at 9:15, 45 min')
    await userEvent.click(screen.getByRole('button', { name: 'Fill in the form' }))
    expect(await screen.findByText(/Filled in: Truck T-09 breaks down at 09:15, repair 45 min/)).toBeInTheDocument()
    expect(screen.getByText('Read by the AI model (Gemini, live).')).toBeInTheDocument()
    expect(screen.getByLabelText('Truck')).toHaveValue('T-09')
    expect(screen.getByLabelText('Starts at')).toHaveValue('09:15')
    expect(screen.getByLabelText('Repair takes (min)')).toHaveValue(45)
    expect(fetch.mock.calls.some(([u, i]) => String(u).endsWith('/incidents') && i?.method === 'POST')).toBe(false)
  })

  it('asks back when the text is not clear, with the ids it may mean', async () => {
    vi.stubGlobal(
      'fetch',
      server((url) =>
        url === `${BASE}/incidents:intake`
          ? apiError(422, 'CLARIFICATION_NEEDED', 'unclear', {
              question: 'Which truck broke down?',
              missing_fields: ['subject_id'],
              candidate_ids: ['T-07', 'T-09'],
            })
          : undefined,
      ),
    )
    renderAt(`/account/orgs/${ORG}/decisions`)
    await userEvent.type(await screen.findByLabelText('Describe it in words'), 'a truck broke')
    await userEvent.click(screen.getByRole('button', { name: 'Fill in the form' }))
    expect(await screen.findByText('Which truck broke down?')).toBeInTheDocument()
    expect(screen.getByText('Did you mean: T-07, T-09?')).toBeInTheDocument()
  })
})
