import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { routes } from './router'

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return router
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

const ORG = '33333333-3333-4333-8333-333333333333'
const OTHER = '44444444-4444-4444-8444-444444444444'
const ME = '11111111-1111-4111-8111-111111111111'

function server(orgs: { org_id: string; name: string }[]) {
  return vi.fn(async (url: string) => {
    if (url === '/api/health') return json({ status: 'ok' })
    if (url === '/api/v2/me')
      return json({
        user_id: ME,
        display_name: 'T',
        memberships: orgs.map((o) => ({ membership_id: o.org_id, org_id: o.org_id, user_id: ME, permissions: ['network:read', 'decision:read', 'incident:report'] })),
      })
    if (url === '/api/v2/orgs') return json({ items: orgs.map((o) => ({ ...o, created_at: '2026-12-05T00:00:00Z' })) })
    if (url.includes('/network/')) return json({ items: [] })
    if (url.includes('/snapshots')) return json({ items: [] })
    if (url.includes('/decisions')) return json({ items: [] })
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

describe('menu items open the current organization (former rebuild placeholders)', () => {
  it.each([
    ['/fleet', 'Trucks', 'vehicles'],
    ['/shipments', 'Shipments', 'shipments'],
    ['/hubs', 'Depots', 'sites'],
  ])('%s opens the Network page on the %s tab', async (path, tab, entity) => {
    vi.stubGlobal('fetch', server([{ org_id: ORG, name: 'Test Freight' }]))
    const router = renderAt(path)
    expect(await screen.findByRole('tab', { name: tab, selected: true })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe(`/account/orgs/${ORG}/network`)
    expect(router.state.location.search).toBe(`?tab=${entity}`)
    expect(screen.queryByText(/being rebuilt/)).not.toBeInTheDocument()
  })

  it.each(['/impact', '/plans/run-1', '/proof', '/report'])('%s opens the Decisions page', async (path) => {
    vi.stubGlobal('fetch', server([{ org_id: ORG, name: 'Test Freight' }]))
    const router = renderAt(path)
    expect(await screen.findByRole('heading', { level: 1, name: 'Decisions' })).toBeInTheDocument()
    expect(await screen.findByText(/^Test Freight · report an incident/)).toBeInTheDocument()
    expect(router.state.location.pathname).toBe(`/account/orgs/${ORG}/decisions`)
    if (path === '/report') expect(router.state.location.hash).toBe('#report')
  })

  it('uses the organization remembered for this tab', async () => {
    sessionStorage.setItem('trace.org', OTHER)
    vi.stubGlobal(
      'fetch',
      server([
        { org_id: ORG, name: 'Test Freight' },
        { org_id: OTHER, name: 'Other Freight' },
      ]),
    )
    const router = renderAt('/fleet')
    expect(await screen.findByRole('heading', { level: 1, name: 'Network & fleet' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe(`/account/orgs/${OTHER}/network`)
  })

  it('without an organization, says so and points to the account page', async () => {
    vi.stubGlobal('fetch', server([]))
    renderAt('/fleet')
    expect(await screen.findByText(/you are not in one yet/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Create or join one in your account' })).toHaveAttribute('href', '/account')
  })
})
