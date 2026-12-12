import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { routes } from '@/app/router'
import { columnBest, planLabel, type RobustnessReport, type VulnerabilityReport } from './resilience'
import { RobustnessView } from './RobustnessView'
import { VulnerabilityView } from './VulnerabilityView'

// Values are the hand-checked engine figures in backend/tests/resilience/README.md (demo world).
const money = (eur: number) => ({ amount_minor: eur * 100, currency: 'EUR' })
const provenance = (origin: 'ENGINE' | 'FIXTURE') => ({ origin, snapshot_hash: 'sha256:' + 'a'.repeat(64), engine_version: '1.0.0' })
const coverage = { strategy: 'n1-beam', evaluation_budget: 600, evaluations_used: 590, nodes_expanded: 0, pruned: 0, exhaustive: false }

const vulnReport = (origin: 'ENGINE' | 'FIXTURE' = 'ENGINE'): VulnerabilityReport => ({
  provenance: provenance(origin),
  coverage,
  failures: [
    {
      failure: 'DRIVER',
      subject_id: 'D-02',
      cost_without_recovery: money(1900),
      cost_after_recovery: money(1900),
      critical_breaches_after_recovery: 1,
      time_to_survive_min: 130,
      best_plan_id: null,
      action_cost: null,
      binding_constraints: [{ leg_id: 'L-25', constraint: 'INCIDENT_DRIVER' }],
    },
    {
      failure: 'VEHICLE',
      subject_id: 'T-07',
      cost_without_recovery: money(3300),
      cost_after_recovery: money(65),
      critical_breaches_after_recovery: 0,
      best_plan_id: 'P-SEARCH-abcdef123456',
      action_cost: money(65),
      binding_constraints: [{ leg_id: 'L-30', constraint: 'HOLD' }],
    },
  ],
})

const robustReport = (origin: 'ENGINE' | 'FIXTURE' = 'ENGINE'): RobustnessReport => ({
  provenance: provenance(origin),
  parameter: 'repair_min',
  grid_values: [30, 90],
  rows: [
    { plan_id: 'P-NO_ACTION-0', costs: [money(3000), money(3300)], max_regret: money(3235) },
    { plan_id: 'P-SEARCH-abcdef123456', costs: [money(65), money(65)], max_regret: money(0) },
  ],
  minimax_regret_plan_id: 'P-SEARCH-abcdef123456',
})

describe('resilience helpers (RES-05)', () => {
  it('labels plans by source and finds the cheapest plan per column', () => {
    expect(planLabel('P-NO_ACTION-0')).toBe('Do nothing')
    expect(planLabel('P-GREEDY-12345678zz')).toBe('Quick fix 12345678')
    expect(planLabel('P-SEARCH-abcdef123456')).toBe('Plan abcdef12')
    expect(columnBest(robustReport())).toEqual([1, 1])
  })
})

describe('VulnerabilityView', () => {
  it('ranks weak spots worst first with engine figures and the honest budget note', () => {
    render(<VulnerabilityView report={vulnReport()} />)
    const rows = screen.getAllByTestId('weak-spot')
    expect(rows).toHaveLength(2)
    expect(within(rows[0]!).getByText('1. Driver D-02')).toBeInTheDocument()
    expect(within(rows[0]!).getByText('(no plan helped)')).toBeInTheDocument()
    expect(within(rows[0]!).getByText('L-25 INCIDENT_DRIVER')).toBeInTheDocument()
    expect(within(rows[1]!).getByText('€65', { selector: 'strong' })).toBeInTheDocument()
    expect(screen.getByText(/590 of 600 simulations/)).toBeInTheDocument()
    expect(screen.getByTestId('origin-badge')).toHaveTextContent('Engine result')
  })

  it('withholds figures that are not engine output', () => {
    render(<VulnerabilityView report={vulnReport('FIXTURE')} />)
    expect(screen.getByRole('alert')).toHaveTextContent('not an engine result')
    expect(screen.queryAllByTestId('weak-spot')).toHaveLength(0)
    expect(screen.queryByText(/€/)).toBeNull()
    expect(screen.queryByText(/simulations/)).toBeNull() // no engine counts either (RES-05 review)
  })
})

describe('RobustnessView', () => {
  it('shows the grid and marks the plan that is safest when the duration is unknown', () => {
    render(<RobustnessView report={robustReport()} />)
    const rows = screen.getAllByTestId('robust-row')
    expect(rows).toHaveLength(2)
    expect(within(rows[1]!).getByText('safest if unsure')).toBeInTheDocument()
    expect(within(rows[0]!).getByText('Do nothing')).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: '90 min' })).toBeInTheDocument()
    // RES-05 review: the cheapest cell is announced, not only bold (both columns: plan 2)
    expect(within(rows[1]!).getAllByText('(cheapest for this duration)')).toHaveLength(2)
    expect(within(rows[0]!).queryByText('(cheapest for this duration)')).toBeNull()
  })

  it('withholds figures that are not engine output', () => {
    render(<RobustnessView report={robustReport('FIXTURE')} />)
    expect(screen.getByRole('alert')).toHaveTextContent('not an engine result')
    expect(screen.queryByRole('table')).toBeNull()
  })
})

// ------------------------------------------------------------------ page, against a mocked API

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const ORG = '33333333-3333-4333-8333-333333333333'
const ME = '11111111-1111-4111-8111-111111111111'
const AN = '55555555-5555-4555-8555-555555555555'
const HASH = 'sha256:' + 'b'.repeat(64)

beforeEach(() => {
  sessionStorage.clear()
  vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
})
afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

function renderPage() {
  const router = createMemoryRouter(routes, { initialEntries: [`/account/orgs/${ORG}/resilience`] })
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
}

describe('Resilience page', () => {
  it('hides the run buttons from a member who may read but not run analyses', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => {
        if (url === '/api/health') return json({ status: 'ok' })
        if (url === '/api/v2/me')
          return json({ user_id: ME, display_name: 'T', memberships: [{ membership_id: 'm', org_id: ORG, user_id: ME, permissions: ['analysis:read'] }] })
        if (url === '/api/v2/orgs') return json({ items: [{ org_id: ORG, name: 'Test Freight', created_at: '2026-12-05T00:00:00Z' }] })
        if (url.startsWith(`/api/v2/orgs/${ORG}/snapshots`))
          return json({ items: [{ snapshot_uuid: 's', snapshot_id: 'S', revision: 1, content_hash: HASH, active: true, created_at: '2026-12-05T00:00:00Z' }] })
        if (url.startsWith(`/api/v2/orgs/${ORG}/incidents`)) return json({ items: [], next_cursor: null })
        if (url === `/api/v2/orgs/${ORG}/vulnerabilities`) return json(vulnReport())
        throw new Error(`unexpected ${url}`)
      }),
    )
    renderPage()
    expect(await screen.findByText('1. Driver D-02')).toBeInTheDocument()
    expect(screen.getByRole('note')).toHaveTextContent('analysis:run')
    expect(screen.queryByRole('button', { name: 'Scan for weak spots' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Check durations' })).toBeNull()
  })

  it('starts an N-1 scan of the active snapshot, waits for the job, then shows the stored report', async () => {
    let scanned = false
    const fetch = vi.fn(async (url: string, init: RequestInit = {}) => {
      if (url === '/api/health') return json({ status: 'ok' })
      if (url === '/api/v2/me')
        return json({
          user_id: ME,
          display_name: 'T',
          memberships: [{ membership_id: 'm', org_id: ORG, user_id: ME, permissions: ['analysis:read', 'analysis:run'] }],
        })
      if (url === '/api/v2/orgs') return json({ items: [{ org_id: ORG, name: 'Test Freight', created_at: '2026-12-05T00:00:00Z' }] })
      if (url.startsWith(`/api/v2/orgs/${ORG}/snapshots`))
        return json({ items: [{ snapshot_uuid: 's', snapshot_id: 'S', revision: 1, content_hash: HASH, active: true, created_at: '2026-12-05T00:00:00Z' }] })
      if (url.startsWith(`/api/v2/orgs/${ORG}/incidents`)) return json({ items: [], next_cursor: null })
      if (url === `/api/v2/orgs/${ORG}/vulnerabilities`)
        return scanned ? json(vulnReport()) : json({ error: { code: 'NOT_FOUND', message: 'none', details: {} } }, 404)
      if (url === `/api/v2/orgs/${ORG}/analyses` && init.method === 'POST')
        return json({ analysis_id: AN, kind: 'n1_scan', snapshot_hash: HASH, scenarios: [], job: { job_id: 'j', status: 'queued' } }, 202)
      if (url === `/api/v2/orgs/${ORG}/analyses/${AN}`) {
        scanned = true
        return json({ analysis_id: AN, kind: 'n1_scan', snapshot_hash: HASH, scenarios: [], job: { job_id: 'j', status: 'succeeded' } })
      }
      throw new Error(`unexpected ${init.method ?? 'GET'} ${url}`)
    })
    vi.stubGlobal('fetch', fetch)
    renderPage()
    expect(await screen.findByText('No scan of this snapshot yet.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Scan for weak spots' }))
    expect(await screen.findByText('1. Driver D-02')).toBeInTheDocument()
    const post = fetch.mock.calls.find(([, i]) => i?.method === 'POST')!
    expect(JSON.parse(String(post[1]!.body))).toMatchObject({ kind: 'n1_scan', snapshot_hash: HASH })
    expect(post[1]?.headers).toMatchObject({ 'X-TRACE-CSRF': '1' })
  })
  it('a retry after a failed scan uses a new idempotency key', async () => {
    const keys: string[] = []
    const fetch = vi.fn(async (url: string, init: RequestInit = {}) => {
      if (url === '/api/health') return json({ status: 'ok' })
      if (url === '/api/v2/me')
        return json({ user_id: ME, display_name: 'T', memberships: [{ membership_id: 'm', org_id: ORG, user_id: ME, permissions: ['analysis:read', 'analysis:run'] }] })
      if (url === '/api/v2/orgs') return json({ items: [{ org_id: ORG, name: 'Test Freight', created_at: '2026-12-05T00:00:00Z' }] })
      if (url.startsWith(`/api/v2/orgs/${ORG}/snapshots`))
        return json({ items: [{ snapshot_uuid: 's', snapshot_id: 'S', revision: 1, content_hash: HASH, active: true, created_at: '2026-12-05T00:00:00Z' }] })
      if (url.startsWith(`/api/v2/orgs/${ORG}/incidents`)) return json({ items: [], next_cursor: null })
      if (url === `/api/v2/orgs/${ORG}/vulnerabilities`) return json({ error: { code: 'NOT_FOUND', message: 'none', details: {} } }, 404)
      if (url === `/api/v2/orgs/${ORG}/analyses` && init.method === 'POST') {
        const key = JSON.parse(String(init.body)).idempotency_key as string
        // like the server: a key it has seen returns that same run, here the failed one
        const seen = keys.includes(key)
        keys.push(key)
        return json(
          { analysis_id: AN, kind: 'n1_scan', snapshot_hash: HASH, scenarios: [], job: { job_id: 'j', status: seen ? 'failed' : 'queued' } },
          seen ? 200 : 202,
        )
      }
      if (url === `/api/v2/orgs/${ORG}/analyses/${AN}`)
        return json({ analysis_id: AN, kind: 'n1_scan', snapshot_hash: HASH, scenarios: [], job: { job_id: 'j', status: 'failed', error_code: 'X', error_message: 'boom' } })
      throw new Error(`unexpected ${init.method ?? 'GET'} ${url}`)
    })
    vi.stubGlobal('fetch', fetch)
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Scan for weak spots' }))
    expect(await screen.findByText('Scan failed: boom')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Scan for weak spots' }))
    // the failed run is skipped and a new one starts under the next key
    await vi.waitFor(() => expect(keys).toHaveLength(3))
    expect(keys[1]).toBe(keys[0])
    expect(keys[2]).toBe(`${keys[0]}-r1`)
  })
})
