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
const JOB = '44444444-4444-4444-8444-444444444444'

beforeEach(() => {
  sessionStorage.clear()
  vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
})
afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('Data page (TEN-05, TEN-06)', () => {
  it('in practice, the file with mistakes shows all 7 problems in plain words; the good file gives a snapshot to switch on', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ status: 'ok' })))
    startPractice('Dana Dispatcher')
    const org = practiceApi.createOrg('Semicolon Logistics')
    renderAt(`/account/orgs/${org.org_id}/data`)
    await userEvent.click(await screen.findByRole('button', { name: 'Sample: a file with mistakes' }))
    const report = await screen.findByRole('region', { name: /6 mistakes to fix/ })
    expect(within(report).getAllByRole('listitem')).toHaveLength(7)
    expect(within(report).getByText('Cold goods on a truck without a fridge')).toBeInTheDocument()
    expect(within(report).getByText('The same ID is used twice')).toBeInTheDocument()
    expect(screen.getByText('No snapshot yet. Import a good file to make the first one.')).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Sample: a good file' }))
    expect(await screen.findByText('The file is good. A new snapshot is ready to switch on.')).toBeInTheDocument()
    await userEvent.click(await screen.findByRole('button', { name: 'Switch on' }))
    expect(await screen.findByText('In use')).toBeInTheDocument()
  })

  it('uploads a CSV with its kind, waits for the check and shows the report', async () => {
    const fetch = vi.fn(async (url: string, init: RequestInit = {}) => {
      if (url === '/api/health') return json({ status: 'ok' })
      if (url === '/api/v2/me')
        return json({
          user_id: ME,
          display_name: 'T',
          memberships: [{ membership_id: 'm', org_id: ORG, user_id: ME, permissions: ['import:run', 'snapshot:read'] }],
        })
      if (url === '/api/v2/orgs') return json({ items: [{ org_id: ORG, name: 'Test Freight', created_at: '2026-12-05T00:00:00Z' }] })
      if (url.startsWith(`/api/v2/orgs/${ORG}/snapshots`)) return json({ items: [], next_cursor: null })
      if (url.startsWith(`/api/v2/orgs/${ORG}/imports?`) && init.method === 'POST')
        return json({ import_id: JOB, format: 'csv', job: { job_id: JOB, status: 'succeeded' } }, 202)
      if (url === `/api/v2/orgs/${ORG}/imports/${JOB}/report`)
        return json({
          valid: false,
          errors: 1,
          warnings: 0,
          counts: {},
          issues: [{ code: 'UNKNOWN_REFERENCE', severity: 'ERROR', path: 'vehicles[0].site_id', entity_id: 'T-99', message: 'unknown site' }],
        })
      throw new Error(`unexpected ${init.method ?? 'GET'} ${url}`)
    })
    vi.stubGlobal('fetch', fetch)
    renderAt(`/account/orgs/${ORG}/data`)
    const input = await screen.findByLabelText(/File/)
    await userEvent.upload(input, new File(['id,site_id\nT-99,NOWHERE\n'], 'trucks.csv', { type: 'text/csv' }))
    await userEvent.selectOptions(screen.getByLabelText('What is in it'), 'vehicles')
    await userEvent.click(screen.getByRole('button', { name: 'Upload and check' }))
    expect(await screen.findByText('Points to something that does not exist')).toBeInTheDocument()
    const post = fetch.mock.calls.find(([, i]) => i?.method === 'POST')!
    expect(post[0]).toBe(`/api/v2/orgs/${ORG}/imports?entity=vehicles`)
    expect(post[1]?.headers).toMatchObject({ 'Content-Type': 'text/csv', 'X-TRACE-CSRF': '1' })
  })

  it('builds a snapshot from the current network (POST /snapshots), waits for the job, then lists it to switch on', async () => {
    const SNAP = '55555555-5555-4555-8555-555555555555'
    let built = false
    const fetch = vi.fn(async (url: string, init: RequestInit = {}) => {
      if (url === '/api/health') return json({ status: 'ok' })
      if (url === '/api/v2/me')
        return json({
          user_id: ME,
          display_name: 'T',
          memberships: [{ membership_id: 'm', org_id: ORG, user_id: ME, permissions: ['snapshot:read', 'snapshot:activate'] }],
        })
      if (url === '/api/v2/orgs') return json({ items: [{ org_id: ORG, name: 'Test Freight', created_at: '2026-12-05T00:00:00Z' }] })
      if (url === `/api/v2/orgs/${ORG}/snapshots` && init.method === 'POST') {
        built = true
        return json({ job_id: JOB, status: 'queued' }, 202)
      }
      if (url === `/api/v2/orgs/${ORG}/jobs/${JOB}`) return json({ job_id: JOB, status: 'succeeded' })
      if (url.startsWith(`/api/v2/orgs/${ORG}/snapshots`))
        return json({
          items: built
            ? [{ snapshot_uuid: SNAP, snapshot_id: 'demo-mini', revision: 2, content_hash: 'sha256:' + 'b'.repeat(64), active: false, created_at: '2026-12-06T10:00:00Z' }]
            : [],
          next_cursor: null,
        })
      throw new Error(`unexpected ${init.method ?? 'GET'} ${url}`)
    })
    vi.stubGlobal('fetch', fetch)
    renderAt(`/account/orgs/${ORG}/data`)
    await userEvent.click(await screen.findByRole('button', { name: 'Build from current network' }))
    expect(await screen.findByText(/Built. Switch it on/, {}, { timeout: 4000 })).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: 'Switch on' })).toBeInTheDocument()
    const post = fetch.mock.calls.find(([u, i]) => u === `/api/v2/orgs/${ORG}/snapshots` && i?.method === 'POST')!
    expect(JSON.parse(post[1]!.body as string).idempotency_key).toMatch(/^compile-/)
    expect(post[1]?.headers).toMatchObject({ 'X-TRACE-CSRF': '1' })
  })
})
