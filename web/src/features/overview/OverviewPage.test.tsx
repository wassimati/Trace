import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { routes } from '@/app/router'
import health from '@/mocks/fixtures/health.json'
import runView from '@/mocks/fixtures/run_view_completed.json'
import world from '@/mocks/local/world_demo_mini.json'
import type { RunView, ScenarioSummary } from '@/api/types'
import { getSessionId, setSessionId } from '@/state/session'
import { formatEur } from '@/features/trace/eventDisplay'
import { DEMO_INCIDENT, formatSimTime } from './demo'

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

function renderAt(path = '/', { strict = false } = {}) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const app = (
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  )
  render(strict ? <StrictMode>{app}</StrictMode> : app)
  return router
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const healthResponse = () => json(health)
const notImplemented = () => json({ error: { code: 'NOT_IMPLEMENTED', message: 'Planned', details: {} } }, 501)

/** The completed fixture run as the live engine would return it (test data only). */
const engineRun = (status = 'COMPLETED') => {
  const run = structuredClone(runView) as unknown as RunView
  const asEngine = (s: ScenarioSummary) => ({ ...s, origin: 'ENGINE' as const })
  return { ...run, status, baseline: asEngine(run.baseline!), candidates: run.candidates.map(asEngine) }
}

const HEADLINE = 'TRACE watches a delivery network (trucks, routes and shipments) and finds the best fix when something breaks.'

/** A backend for the Overview: health, the world, the demo session and run (running once, then completed). */
function liveBackend() {
  let polls = 0
  return vi.fn(async (url: string, init: RequestInit = {}) => {
    // Like the real fetch: a request takes a moment, and an aborted one rejects.
    await new Promise((resolve) => setTimeout(resolve, 5))
    if (init.signal?.aborted) throw new DOMException('The operation was aborted.', 'AbortError')
    if (url === '/api/health') return healthResponse()
    if (url === '/api/world') return json(world)
    if (url === '/api/sessions') return json({ session_id: 's_demo', world_id: 'demo-mini', world_version: 1 }, 201)
    if (url === '/api/runs') return json({ run_id: 'run-demo', status: 'RECEIVED' }, 202)
    if (url === '/api/runs/run-demo') return json(engineRun(polls++ === 0 ? 'EVALUATING' : 'COMPLETED'))
    throw new Error(`unexpected ${init.method ?? 'GET'} ${url}`)
  })
}

beforeEach(() => {
  setSessionId(null)
  sessionStorage.clear()
  vi.stubGlobal('ResizeObserver', ResizeObserverStub)
})
afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('Overview', () => {
  it('shows the demo costs from a live engine run in api mode, labelled ENGINE', async () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
    const fetchMock = liveBackend()
    vi.stubGlobal('fetch', fetchMock)
    renderAt()
    expect(screen.getByRole('heading', { level: 1, name: HEADLINE })).toBeInTheDocument()
    expect(await screen.findByText('Running the demo incident on the engine…')).toBeInTheDocument()

    expect(await screen.findByText('€3,300')).toBeInTheDocument() // no action
    expect(screen.getByText('€1,660')).toBeInTheDocument() // greedy
    expect(screen.getByText('€65')).toBeInTheDocument() // recommended
    expect(screen.getByText('ENGINE')).toBeInTheDocument()
    expect(screen.getByText('Computed by the deterministic engine for this incident.')).toBeInTheDocument()
    expect(screen.queryByText(/not engine output/)).not.toBeInTheDocument()
    expect(screen.getByText(/Refrigerated truck/)).toHaveTextContent('Refrigerated truck T-07 failed its cooling check at 08:20')
    // The fleet counted from the world, read with the demo session as well.
    const fleet = screen.getByRole('list', { name: "Today's network" })
    expect(fleet).toHaveTextContent('5 trucks (4 refrigerated, 1 dry)')
    expect(fleet).toHaveTextContent('4 routes')
    expect(fleet).toHaveTextContent('4 shipments today, 2 critical')
    const worldRead = fetchMock.mock.calls.find(([url]) => url === '/api/world')!
    expect((worldRead[1]!.headers as Record<string, string>)['X-Trace-Session']).toBe('s_demo')
    expect(fetchMock.mock.calls.filter(([url]) => url === '/api/sessions')).toHaveLength(1)
    expect(document.title).toBe('Overview · TRACE')

    // Its own session (never the user's), a structured DETERMINISTIC run, one key for every visit.
    const create = fetchMock.mock.calls.find(([url]) => url === '/api/runs')!
    expect((create[1]!.headers as Record<string, string>)['X-Trace-Session']).toBe('s_demo')
    expect(JSON.parse(create[1]!.body as string)).toEqual({
      incident: DEMO_INCIDENT,
      mode: 'DETERMINISTIC',
      idempotency_key: 'overview-demo-run',
    })
    expect(getSessionId()).toBeNull()
  })

  it('shows the numbers and the fleet under StrictMode, with one demo session for both', async () => {
    // StrictMode (as in dev) mounts twice: the first mount's cancelled queries must not fail the
    // shared demo-session request the story and the world wait on.
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
    const fetchMock = liveBackend()
    vi.stubGlobal('fetch', fetchMock)
    renderAt('/', { strict: true })
    expect(await screen.findByText('€65', {}, { timeout: 5000 })).toBeInTheDocument()
    expect(await screen.findByRole('list', { name: "Today's network" })).toHaveTextContent('5 trucks')
    expect(fetchMock.mock.calls.filter(([url]) => url === '/api/sessions')).toHaveLength(1)
  })

  it('reuses the stored demo session on a later visit', async () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
    sessionStorage.setItem('trace.demoSessionId', 's_earlier')
    const fetchMock = liveBackend()
    vi.stubGlobal('fetch', fetchMock)
    renderAt()
    expect(await screen.findByText('€65')).toBeInTheDocument()
    expect(fetchMock.mock.calls.some(([url]) => url === '/api/sessions')).toBe(false)
    const create = fetchMock.mock.calls.find(([url]) => url === '/api/runs')!
    expect((create[1]!.headers as Record<string, string>)['X-Trace-Session']).toBe('s_earlier')
  })

  it('tells the story without numbers when the demo run cannot be started', async () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
    vi.stubGlobal('fetch', vi.fn(async (url: string) => (url === '/api/health' ? healthResponse() : notImplemented())))
    renderAt()
    expect(await screen.findByText(/Doing nothing makes a critical cold shipment miss its delivery/)).toBeInTheDocument()
    expect(document.querySelector('main')!.textContent).not.toMatch(/€/)
  })

  it('shows the demo costs from the fixture run in mock mode, labelled FIXTURE', async () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'mock')
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('mock mode must not call fetch')))
    renderAt()
    const baseline = formatEur(runView.baseline.metrics.objective_eur)
    const recommended = formatEur(runView.candidates.find((s) => s.scenario_id === runView.recommendation.scenario_id)!.metrics.objective_eur)
    expect(await screen.findByText(baseline, {}, { timeout: 5000 })).toBeInTheDocument()
    expect(screen.getByText(recommended)).toBeInTheDocument()
    expect([baseline, recommended]).toEqual(['€3,300', '€65'])
    expect(screen.getByText('€1,660')).toBeInTheDocument() // greedy
    expect(screen.getByText('FIXTURE')).toBeInTheDocument()
    expect(screen.getByText(/not engine output/)).toBeInTheDocument()
  })

  it('shows one system status line from /api/health', async () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
    vi.stubGlobal('fetch', vi.fn(async (url: string) => (url === '/api/health' ? healthResponse() : notImplemented())))
    renderAt()
    const status = screen.getByRole('region', { name: 'System status' })
    expect(await screen.findByText('Engine not ready')).toBeInTheDocument()
    expect(status).toHaveTextContent('LLM off')
    expect(status).toHaveTextContent('Agents not ready')
    expect(screen.queryByText(/Workstreams/)).not.toBeInTheDocument()
  })

  it('says when the backend is unreachable', async () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('fetch failed')))
    renderAt()
    expect(await screen.findByText('Backend unreachable')).toBeInTheDocument()
    expect(await screen.findByText(/Doing nothing makes a critical cold shipment miss its delivery/)).toBeInTheDocument()
    expect(document.querySelector('main')!.textContent).not.toMatch(/€/)
  })

  it('"See what happens" opens the guided step 1 with the demo breakdown and AI ideas on', async () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'mock')
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('mock mode must not call fetch')))
    const router = renderAt()
    await userEvent.click(screen.getByRole('link', { name: /See what happens/ }))
    expect(router.state.location.pathname).toBe('/guided')
    // The sentence names the truck's type and place once the world has loaded.
    expect(
      await screen.findByText('Truck T-07 (refrigerated, at North Hub) breaks down at 08:20; the repair takes 1 h 30 min.'),
    ).toHaveAttribute('data-testid', 'incident-sentence')
    expect(screen.getByRole('checkbox', { name: /Also ask the AI for ideas/ })).toBeChecked()
  })

  it('"Report another breakdown" opens step 1 with AI ideas off', async () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'mock')
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('mock mode must not call fetch')))
    const router = renderAt()
    await userEvent.click(screen.getByRole('link', { name: 'Report another breakdown' }))
    expect(router.state.location.pathname).toBe('/guided')
    expect(screen.getByRole('checkbox', { name: /Also ask the AI for ideas/ })).not.toBeChecked()
  })

  it('has a reduced-motion-safe illustration with a text alternative', () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
    vi.stubGlobal('fetch', vi.fn(async (url: string) => (url === '/api/health' ? healthResponse() : notImplemented())))
    renderAt()
    expect(screen.getByRole('img', { name: /truck T-07 fails/ })).toBeInTheDocument()
  })

  it('states the problem TRACE solves before how it works', () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
    vi.stubGlobal('fetch', vi.fn(async (url: string) => (url === '/api/health' ? healthResponse() : notImplemented())))
    renderAt()
    const problem = screen.getByRole('region', { name: /the damage rarely stays local/ })
    expect(problem).toHaveTextContent('The quick fix can backfire')
    expect(problem).toHaveTextContent("TRACE's answer")
    const headings = screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)
    expect(headings.indexOf('When one truck breaks, the damage rarely stays local')).toBeLessThan(
      headings.indexOf('From an incident to a decision in three steps'),
    )
  })

  it('explains every code shown in the illustration', () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
    vi.stubGlobal('fetch', vi.fn(async (url: string) => (url === '/api/health' ? healthResponse() : notImplemented())))
    renderAt()
    const terms = screen.getAllByRole('term').map((t) => t.textContent)
    expect(terms).toEqual(['T-07', 'L-12 · L-30 · L-14', 'North · X-dock', 'SH-21'])
  })
})

describe('formatSimTime', () => {
  it('formats minutes from 00:00', () => {
    expect(formatSimTime(500)).toBe('08:20')
    expect(formatSimTime(810)).toBe('13:30')
  })
})
