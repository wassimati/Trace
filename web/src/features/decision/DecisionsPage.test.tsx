import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { routes } from '@/app/router'
import { practiceApi, startPractice } from '@/api/practice'

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

const ORG = '33333333-3333-4333-8333-333333333333'
const ME = '11111111-1111-4111-8111-111111111111'
const INC = '55555555-5555-4555-8555-555555555555'
const OLD = `sha256:${'a'.repeat(64)}`
const NEW = `sha256:${'b'.repeat(64)}`
const money = (amount_minor: number) => ({ amount_minor, currency: 'EUR' })

/** Hand-written test data shaped like the v2 API (not engine output). */
function analysis(id: string, hash: string) {
  const metrics = (cost: number, late: number) => ({ objective: money(cost), action_cost: money(cost), penalty: money(0), on_time: 4 - late, late, unfulfilled: 0 })
  return {
    analysis_id: id,
    kind: 'recover',
    snapshot_hash: hash,
    job: { job_id: id, status: 'succeeded' },
    recommended_plan_id: 'P-1',
    scenarios: [
      { scenario_id: 'S-2', plan_id: 'P-2', feasible: true, metrics: metrics(16_600, 1) },
      { scenario_id: 'S-1', plan_id: 'P-1', feasible: true, metrics: metrics(6_500, 0) },
    ],
  }
}

function server({ approve }: { approve: 'ok' | 'stale' }) {
  let analyses = 0
  return vi.fn(async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? 'GET'
    if (url === '/api/health') return json({ status: 'ok' })
    if (url === '/api/v2/me')
      return json({
        user_id: ME,
        display_name: 'T',
        memberships: [{ membership_id: 'm', org_id: ORG, user_id: ME, permissions: ['incident:report', 'analysis:run', 'analysis:read', 'decision:approve', 'decision:read', 'network:read'] }],
      })
    if (url === '/api/v2/orgs') return json({ items: [{ org_id: ORG, name: 'Test Freight', created_at: '2026-12-05T00:00:00Z' }] })
    if (url.startsWith(`/api/v2/orgs/${ORG}/snapshots`))
      return json({ items: [{ snapshot_uuid: 's2', snapshot_id: 'demo', revision: 2, content_hash: NEW, active: true, created_at: '2026-12-05T00:00:00Z' }] })
    if (url.startsWith(`/api/v2/orgs/${ORG}/network/vehicles`)) return json({ items: [{ id: 'T-07', entity: 'vehicles', data: {}, version: 1 }] })
    if (url.startsWith(`/api/v2/orgs/${ORG}/incidents`))
      return json({ items: [{ incident_uuid: INC, draft: { subject_id: 'T-07', at_min: 500, expected_duration_min: 90 }, created_at: '2026-12-05T00:00:00Z' }] })
    if (url === `/api/v2/orgs/${ORG}/analyses` && method === 'POST') {
      analyses += 1
      // the first check was made on the old snapshot; checking again uses the active one
      const body = JSON.parse(init.body as string)
      return json(analysis(`an-${analyses}`, analyses === 1 ? OLD : body.snapshot_hash), 202)
    }
    if (url.startsWith(`/api/v2/orgs/${ORG}/analyses/an-`)) {
      const n = Number(url.split('an-')[1])
      return json(analysis(`an-${n}`, n === 1 ? OLD : NEW))
    }
    if (url.startsWith(`/api/v2/orgs/${ORG}/decisions`) && method === 'POST') {
      if (approve === 'stale')
        return json({ error: { code: 'STALE_SNAPSHOT', message: 'changed', details: { changed: [{ entity: 'vehicles', id: 'T-03', change: 'modified' }] } } }, 409)
      return json({ decision_id: 'd', plan_id: 'P-1', sequence: 1, objective: money(6500), status: 'APPROVED', approved_at: '2026-12-05T00:00:00Z' }, 201)
    }
    if (url.startsWith(`/api/v2/orgs/${ORG}/decisions`)) return json({ items: [] })
    throw new Error(`unexpected ${method} ${url}`)
  })
}

beforeEach(() => {
  sessionStorage.clear()
  vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
})
afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('Decisions page (TEN-07)', () => {
  it('a plan checked on an old snapshot cannot be approved until it is checked again', async () => {
    const fetch = server({ approve: 'ok' })
    vi.stubGlobal('fetch', fetch)
    renderAt(`/account/orgs/${ORG}/decisions`)
    expect(await screen.findByText('Truck T-07 breaks down at 08:20, repair 90 min')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Find fixes' }))
    expect(await screen.findByText(/The network changed since this check/)).toBeInTheDocument()
    for (const b of screen.getAllByRole('button', { name: 'Approve' })) expect(b).toBeDisabled()

    await userEvent.click(screen.getByRole('button', { name: 'Check again' }))
    await vi.waitFor(() => expect(screen.queryByText(/The network changed since this check/)).not.toBeInTheDocument())
    const rows = within(screen.getByText('Recommended').closest('ul')!).getAllByRole('listitem')
    expect(within(rows[0]!).getByText('€65.00')).toBeInTheDocument() // cheapest first
    expect(within(rows[0]!).getByText('Recommended')).toBeInTheDocument()
    await userEvent.click(within(rows[0]!).getByRole('button', { name: 'Approve' }))
    expect(await screen.findByText(/Approved. Nothing is sent to drivers automatically./)).toBeInTheDocument()

    const post = fetch.mock.calls.find(([u, i]) => String(u).endsWith('/decisions') && i?.method === 'POST')!
    expect(JSON.parse(post[1]!.body as string)).toMatchObject({
      analysis_id: 'an-2',
      plan_id: 'P-1',
      base_snapshot_hash: NEW,
      expected_objective: { amount_minor: 6500, currency: 'EUR' },
    })
  })

  it('when the server answers STALE_SNAPSHOT, approving stops and asks to check again', async () => {
    vi.stubGlobal('fetch', server({ approve: 'stale' }))
    renderAt(`/account/orgs/${ORG}/decisions`)
    await userEvent.click(await screen.findByRole('button', { name: 'Find fixes' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Check again' }))
    await vi.waitFor(() => expect(screen.queryByText(/The network changed/)).not.toBeInTheDocument())
    await userEvent.click(screen.getAllByRole('button', { name: 'Approve' })[0]!)
    expect(await screen.findByText(/The network changed since this check \(vehicles\/T-03\)/)).toBeInTheDocument()
    for (const b of screen.getAllByRole('button', { name: 'Approve' })) expect(b).toBeDisabled()
    // checked on the active snapshot and still stale: the edits need a new snapshot first
    expect(screen.getByRole('link', { name: 'Data page' })).toHaveAttribute('href', `/account/orgs/${ORG}/data`)
  })

  it('practice mode says plainly that approval needs the real engine', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ status: 'ok' })))
    startPractice('Dana Dispatcher')
    const org = practiceApi.createOrg('Semicolon Logistics')
    renderAt(`/account/orgs/${org.org_id}/decisions`)
    expect(await screen.findByText(/needs the real engine/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument()
  })
})
