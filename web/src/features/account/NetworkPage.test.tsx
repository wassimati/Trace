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
const SITE = { id: 'HUB-N', name: 'North Hub', kind: 'HUB', open_min: 0, close_min: 1440, timezone: 'Europe/Paris' }

beforeEach(() => {
  sessionStorage.clear()
  vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
})
afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('Network page (TEN-04)', () => {
  it('in practice, shows the demo network and saves an edit as a new version', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ status: 'ok' })))
    startPractice('Dana Dispatcher')
    const org = practiceApi.createOrg('Semicolon Logistics')
    renderAt(`/account/orgs/${org.org_id}/network`)
    expect(await screen.findByRole('heading', { name: 'Network of Semicolon Logistics' })).toBeInTheDocument()
    const depots = await screen.findByRole('region', { name: 'Depots' })
    expect(within(depots).getByText('North Hub')).toBeInTheDocument()
    await userEvent.click(within(depots).getByRole('button', { name: 'Edit HUB-N' }))
    const name = screen.getByLabelText('name')
    await userEvent.clear(name)
    await userEvent.type(name, 'North Depot')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(await within(depots).findByText('North Depot')).toBeInTheDocument()
    expect(practiceApi.listNetwork(org.org_id, 'sites').find((r) => r.id === 'HUB-N')?.version).toBe(2)

    await userEvent.click(screen.getByRole('tab', { name: 'Trucks' }))
    expect(await screen.findByText('T-07')).toBeInTheDocument()
  })

  it('sends the version in If-Match and explains when someone else changed the record', async () => {
    const fetch = vi.fn(async (url: string, init: RequestInit = {}) => {
      if (url === '/api/health') return json({ status: 'ok' })
      if (url === '/api/v2/me')
        return json({
          user_id: ME,
          display_name: 'T',
          memberships: [{ membership_id: 'm', org_id: ORG, user_id: ME, permissions: ['network:read', 'network:write'] }],
        })
      if (url === '/api/v2/orgs') return json({ items: [{ org_id: ORG, name: 'Test Freight', created_at: '2026-12-05T00:00:00Z' }] })
      if (url.startsWith(`/api/v2/orgs/${ORG}/network/sites?`))
        return json({ items: [{ id: 'HUB-N', entity: 'sites', data: SITE, version: 3 }], next_cursor: null })
      if (init.method === 'PUT')
        return json({ error: { code: 'PRECONDITION_FAILED', message: 'changed', details: { current_version: 4 } } }, 412)
      throw new Error(`unexpected ${url}`)
    })
    vi.stubGlobal('fetch', fetch)
    renderAt(`/account/orgs/${ORG}/network`)
    await userEvent.click(await screen.findByRole('button', { name: 'Edit HUB-N' }))
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByText(/Someone changed this record while you were editing/)).toBeInTheDocument()
    const put = fetch.mock.calls.find(([, i]) => i?.method === 'PUT')!
    expect(put[0]).toBe(`/api/v2/orgs/${ORG}/network/sites/HUB-N`)
    expect(put[1]?.headers).toMatchObject({ 'If-Match': '3', 'X-TRACE-CSRF': '1' })
  })
})
