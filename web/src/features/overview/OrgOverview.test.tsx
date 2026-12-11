import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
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

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const apiError = (status: number, code: string) => json({ error: { code, message: code, details: {} } }, status)

const ORG = '33333333-3333-4333-8333-333333333333'
const ME = '11111111-1111-4111-8111-111111111111'
const BASE = `/api/v2/orgs/${ORG}`
const money = (amount_minor: number) => ({ amount_minor, currency: 'EUR' })
const rec = (entity: string, n: number) => ({ items: Array.from({ length: n }, (_, i) => ({ id: `${entity}-${i}`, entity, data: {}, version: 1 })) })

type Over = Record<string, () => Response>

/** Hand-written test data shaped like the v2 API (not engine output). */
function server(over: Over = {}, orgs = [{ org_id: ORG, name: 'Test Freight' }]) {
  return vi.fn(async (url: string) => {
    for (const [prefix, reply] of Object.entries(over)) if (url.startsWith(prefix)) return reply()
    if (url === '/api/health') return json({ status: 'ok', engine_ready: true, agents_ready: true, llm_enabled: false, version: '2.0.0' })
    if (url === '/api/v2/me')
      return json({ user_id: ME, display_name: 'T', memberships: orgs.map((o) => ({ membership_id: 'm', org_id: o.org_id, user_id: ME, permissions: [] })) })
    if (url === '/api/v2/orgs') return json({ items: orgs.map((o) => ({ ...o, created_at: '2026-12-05T00:00:00Z' })) })
    if (url.startsWith(`${BASE}/snapshots`))
      return json({ items: [{ snapshot_uuid: 's', snapshot_id: 'week-49', revision: 3, content_hash: `sha256:${'c'.repeat(64)}`, active: true, created_at: '2026-12-05T00:00:00Z' }] })
    const m = url.match(/\/network\/(\w+)/)
    if (m) return json(rec(m[1]!, { sites: 3, vehicles: 5, drivers: 6, lanes: 4, legs: 12, shipments: 20 }[m[1]!] ?? 0))
    if (url.startsWith(`${BASE}/incidents`))
      return json({ items: [{ incident_uuid: 'i1', draft: { kind: 'DRIVER_UNAVAILABLE', subject_id: 'D-4', at_min: 420, expected_duration_min: 60 }, created_at: '2026-12-05T00:00:00Z' }] })
    if (url.startsWith(`${BASE}/decisions`))
      return json({
        items: [
          { decision_id: 'd1', plan_id: 'P-1', sequence: 1, objective: money(6500), status: 'APPROVED', approved_at: '2026-12-05T00:00:00Z' },
          { decision_id: 'd2', plan_id: 'P-7', sequence: 2, objective: money(12000), status: 'APPROVED', approved_at: '2026-12-05T01:00:00Z' },
        ],
      })
    if (url.startsWith(`${BASE}/vulnerabilities`))
      return json({
        coverage: {},
        provenance: { origin: 'ENGINE', engine_version: 't', snapshot_hash: 'h' },
        failures: ['T-1', 'T-2', 'T-3', 'T-4'].map((id, i) => ({
          failure: 'VEHICLE',
          subject_id: id,
          cost_without_recovery: money(90_000 - i * 10_000),
          cost_after_recovery: money(40_000 - i * 10_000),
          critical_breaches_after_recovery: i === 0 ? 1 : 0,
        })),
      })
    throw new Error(`unexpected ${url}`)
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

describe("Overview of a real organization", () => {
  it("shows the organization's own snapshot, network, incidents, decisions and weak spots", async () => {
    const fetch = server()
    vi.stubGlobal('fetch', fetch)
    renderAt('/overview')
    expect(await screen.findByText('Test Freight · your delivery network')).toBeInTheDocument()

    const snap = screen.getByRole('region', { name: 'Active snapshot' })
    expect(await within(snap).findByText('week-49')).toBeInTheDocument()

    const net = screen.getByRole('region', { name: 'Network' })
    expect(await within(net).findByText('20')).toBeInTheDocument()
    expect(within(net).getByRole('link', { name: 'Trucks' })).toHaveAttribute('href', `/account/orgs/${ORG}/network?tab=vehicles`)

    const inc = screen.getByRole('region', { name: 'Latest incidents' })
    expect(await within(inc).findByText('Driver D-4 unavailable at 07:00 for 60 min')).toBeInTheDocument()

    const dec = screen.getByRole('region', { name: 'Latest approved decisions' })
    const rows = await within(dec).findAllByRole('listitem')
    expect(rows[0]).toHaveTextContent('#2 P-7') // newest first
    expect(rows[0]).toHaveTextContent('€120')

    const weak = screen.getByRole('region', { name: 'Weak spots' })
    const spots = await within(weak).findAllByRole('listitem')
    expect(spots).toHaveLength(3)
    expect(spots[0]).toHaveTextContent('Truck T-1 fails')
    expect(spots[0]).toHaveTextContent('€400 after recovery · 1 critical')

    // the demo run is not loaded for a real organization
    expect(fetch.mock.calls.some(([u]) => String(u).startsWith('/api/demo') || String(u).startsWith('/api/runs'))).toBe(false)
    expect(screen.queryByText(/synthetic data, no real company/)).not.toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'System status' })).toBeInTheDocument()
  })

  it('shows empty states with the next step, and a missing scan is not an error', async () => {
    vi.stubGlobal(
      'fetch',
      server({
        [`${BASE}/snapshots`]: () => json({ items: [] }),
        [`${BASE}/incidents`]: () => json({ items: [] }),
        [`${BASE}/decisions`]: () => json({ items: [] }),
        [`${BASE}/vulnerabilities`]: () => apiError(404, 'NOT_FOUND'),
      }),
    )
    renderAt('/overview')
    expect(await screen.findByText(/No snapshot is switched on yet/)).toBeInTheDocument()
    expect(await screen.findByText(/No incident reported/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Report one' })).toHaveAttribute('href', `/account/orgs/${ORG}/decisions#report`)
    expect(await screen.findByText('No plan approved yet.')).toBeInTheDocument()
    expect(await screen.findByText(/No weak-spot scan on the active snapshot yet/)).toBeInTheDocument()
  })

  it('one failing card does not blank the others, and a forbidden card says why', async () => {
    vi.stubGlobal('fetch', server({ [`${BASE}/decisions`]: () => apiError(403, 'FORBIDDEN') }))
    renderAt('/overview')
    const dec = await screen.findByRole('region', { name: 'Latest approved decisions' })
    expect(await within(dec).findByText(/Your role cannot see this/)).toBeInTheDocument()
    expect(await screen.findByText('week-49')).toBeInTheDocument()
  })

  it('a scan that did not come from the engine shows no figures', async () => {
    vi.stubGlobal(
      'fetch',
      server({
        [`${BASE}/vulnerabilities`]: () =>
          json({ coverage: {}, provenance: { origin: 'FIXTURE', engine_version: 't', snapshot_hash: 'h' }, failures: [] }),
      }),
    )
    renderAt('/overview')
    expect(await screen.findByText(/did not come from the engine/)).toBeInTheDocument()
  })

  it('a real account without an organization sees the labelled demo and where to create one', async () => {
    vi.stubGlobal('fetch', server({}, []))
    renderAt('/overview')
    expect(await screen.findByText(/You are not in an organization yet/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Create or join one in your account' })).toHaveAttribute('href', '/account')
  })
})
