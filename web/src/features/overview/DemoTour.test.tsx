import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { StrictMode } from 'react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { startPractice } from '@/api/practice'
import { routes } from '@/app/router'
import type { RunView, ScenarioSummary } from '@/api/types'
import health from '@/mocks/fixtures/health.json'
import runView from '@/mocks/fixtures/run_view_completed.json'
import world from '@/mocks/local/world_demo_mini.json'
import { getSessionId, setSessionId } from '@/state/session'
import { DEMO_INCIDENT } from './demo'

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

function renderAt(path = '/demo', { strict = false } = {}) {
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
const notImplemented = () => json({ error: { code: 'NOT_IMPLEMENTED', message: 'Planned', details: {} } }, 501)

/** The completed fixture run as the live engine would return it (test data only). */
const engineRun = (status = 'COMPLETED') => {
  const run = structuredClone(runView) as unknown as RunView
  const asEngine = (s: ScenarioSummary) => ({ ...s, origin: 'ENGINE' as const })
  return { ...run, status, baseline: asEngine(run.baseline!), candidates: run.candidates.map(asEngine) }
}

/** A backend for the demo: health, the world, the demo session and run (running once, then completed). */
function liveBackend() {
  let polls = 0
  return vi.fn(async (url: string, init: RequestInit = {}) => {
    // Like the real fetch: a request takes a moment, and an aborted one rejects.
    await new Promise((resolve) => setTimeout(resolve, 5))
    if (init.signal?.aborted) throw new DOMException('The operation was aborted.', 'AbortError')
    if (url === '/api/health') return json(health)
    if (url === '/api/world') return json(world)
    if (url === '/api/sessions') return json({ session_id: 's_demo', world_id: 'demo-mini', world_version: 1 }, 201)
    if (url === '/api/runs') return json({ run_id: 'run-demo', status: 'RECEIVED' }, 202)
    if (url === '/api/runs/run-demo') return json(engineRun(polls++ === 0 ? 'EVALUATING' : 'COMPLETED'))
    throw new Error(`unexpected ${init.method ?? 'GET'} ${url}`)
  })
}

const title = () => screen.getByRole('heading', { level: 1 })

beforeEach(() => {
  vi.stubEnv('VITE_TRACE_DATA_MODE', 'mock')
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('mock mode must not call fetch')))
  if (!('ResizeObserver' in globalThis)) vi.stubGlobal('ResizeObserver', ResizeObserverStub)
  setSessionId(null)
  sessionStorage.clear()
  startPractice('Dana Dispatcher') // the app needs a signed-in user; practice mode counts
})
afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('DemoTour (mock mode)', () => {
  it('walks through five slides with Next and Back, moving focus to each title', async () => {
    const user = userEvent.setup()
    renderAt()
    expect(document.title).toBe('Demo · TRACE')
    expect(title()).toHaveTextContent('What TRACE does')
    expect(screen.getByRole('button', { name: /Back/ })).toBeDisabled()
    expect(await screen.findByText('Truck (5 today)')).toBeInTheDocument() // real counts from the world

    await user.click(screen.getByRole('button', { name: /Next/ }))
    expect(title()).toHaveTextContent('08:20: truck T-07 breaks down')
    expect(title()).toHaveFocus()
    expect(screen.getByRole('img', { name: /truck T-07 fails/ })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /Next/ }))
    expect(title()).toHaveTextContent('How TRACE finds a fix')
    await user.click(screen.getByRole('button', { name: /Back/ }))
    expect(title()).toHaveTextContent('08:20: truck T-07 breaks down')
  })

  it('shows the demo run numbers with their origin on "The result"', async () => {
    const user = userEvent.setup()
    renderAt()
    await user.click(screen.getByRole('button', { name: /Slide 4: The result/ }))
    expect(await screen.findByText(/TRACE saves/)).toHaveTextContent('TRACE saves €3,235 compared with doing nothing.')
    const moves = screen.getByRole('region', { name: "TRACE's fix, move by move" })
    expect(within(moves).getAllByRole('listitem')).toHaveLength(3)
    expect(moves).toHaveTextContent('Transfer shipment SH-21')
    // Mock data is labelled: never presented as engine output.
    expect(screen.getAllByText(/FIXTURE: illustrative values, not computed by the engine/).length).toBeGreaterThan(0)
  })

  it('"Skip the demo" opens step 1 ready for the user\'s own words', async () => {
    const user = userEvent.setup()
    const router = renderAt()
    await user.click(screen.getByRole('link', { name: /Skip the demo/ }))
    expect(router.state.location.pathname).toBe('/guided')
    const box = screen.getByRole('textbox', { name: 'Describe the truck breakdown' })
    await user.click(screen.getByRole('button', { name: 'Truck T-07 broke down at 08:20, the repair takes 90 minutes.' }))
    expect(box).toHaveValue('Truck T-07 broke down at 08:20, the repair takes 90 minutes.')
  })

  it('ends with the two ways to start', async () => {
    const user = userEvent.setup()
    renderAt()
    await user.click(screen.getByRole('button', { name: /Slide 5: Your turn/ }))
    expect(screen.queryByRole('button', { name: /Next/ })).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Try this example step by step/ })).toHaveAttribute('href', '/guided')
    expect(screen.getByRole('link', { name: /Describe my own problem/ })).toHaveAttribute('href', '/guided')
  })
})

describe('DemoTour (api mode: a live engine run in its own session)', () => {
  beforeEach(() => vi.stubEnv('VITE_TRACE_DATA_MODE', 'api'))

  it('shows the demo costs from the engine, labelled as engine output', async () => {
    const user = userEvent.setup()
    const fetchMock = liveBackend()
    vi.stubGlobal('fetch', fetchMock)
    renderAt()
    // The world's real counts, read with the demo session.
    expect(await screen.findByText('Truck (5 today)')).toBeInTheDocument()
    const worldRead = fetchMock.mock.calls.find(([url]) => url === '/api/world')!
    expect((worldRead[1]!.headers as Record<string, string>)['X-Trace-Session']).toBe('s_demo')

    await user.click(screen.getByRole('button', { name: /Slide 4: The result/ }))
    expect(await screen.findByText('€3,300', {}, { timeout: 5000 })).toBeInTheDocument() // no action
    expect(screen.getByText('€1,660')).toBeInTheDocument() // greedy
    expect(screen.getByText('€65')).toBeInTheDocument() // recommended
    expect(screen.getByText('Computed by the simulation engine for this breakdown.')).toBeInTheDocument()
    expect(screen.queryByText(/not computed by the engine/)).not.toBeInTheDocument()

    // Its own session (never the user's), a structured DETERMINISTIC run, one key for every visit.
    expect(fetchMock.mock.calls.filter(([url]) => url === '/api/sessions')).toHaveLength(1)
    const create = fetchMock.mock.calls.find(([url]) => url === '/api/runs')!
    expect((create[1]!.headers as Record<string, string>)['X-Trace-Session']).toBe('s_demo')
    expect(JSON.parse(create[1]!.body as string)).toEqual({
      incident: DEMO_INCIDENT,
      mode: 'DETERMINISTIC',
      idempotency_key: 'overview-demo-run',
    })
    expect(getSessionId()).toBeNull()
  })

  it('works under StrictMode, with one demo session for the numbers and the world', async () => {
    // StrictMode (as in dev) mounts twice: the first mount's cancelled queries must not fail the
    // shared demo-session request the story and the world wait on.
    const fetchMock = liveBackend()
    vi.stubGlobal('fetch', fetchMock)
    renderAt('/demo', { strict: true })
    expect(await screen.findByText('Truck (5 today)', {}, { timeout: 5000 })).toBeInTheDocument()
    await vi.waitFor(() => expect(fetchMock.mock.calls.some(([url]) => url === '/api/runs/run-demo')).toBe(true))
    expect(fetchMock.mock.calls.filter(([url]) => url === '/api/sessions')).toHaveLength(1)
  })

  it('reuses the stored demo session on a later visit', async () => {
    sessionStorage.setItem('trace.demoSessionId', 's_earlier')
    const fetchMock = liveBackend()
    vi.stubGlobal('fetch', fetchMock)
    renderAt()
    await vi.waitFor(() => expect(fetchMock.mock.calls.some(([url]) => url === '/api/runs')).toBe(true))
    expect(fetchMock.mock.calls.some(([url]) => url === '/api/sessions')).toBe(false)
    const create = fetchMock.mock.calls.find(([url]) => url === '/api/runs')!
    expect((create[1]!.headers as Record<string, string>)['X-Trace-Session']).toBe('s_earlier')
  })

  it('explains in words, with no numbers, when the demo run cannot be started', async () => {
    const user = userEvent.setup()
    vi.stubGlobal('fetch', vi.fn(async (url: string) => (url === '/api/health' ? json(health) : notImplemented())))
    renderAt()
    await user.click(screen.getByRole('button', { name: /Slide 4: The result/ }))
    expect(await screen.findByText(/TRACE shows what doing nothing costs/)).toBeInTheDocument()
    expect(screen.getByRole('main').textContent).not.toMatch(/€/)
  })
})

// VIS-01 (Aya 2). These two tests were written for the former Home page; Aya 1's welcome-page
// redesign moved the explanations into this demo, so the problem section and the map key now sit
// on the breakdown slide, next to the same illustration. Assertions unchanged, except that "before
// how it works" is now the slide order (the Home section "From an incident to a decision in three
// steps" became the slide "How TRACE finds a fix").
describe('VIS-01 problem section and map key on the demo', () => {
  const breakdownSlide = async () => {
    const user = userEvent.setup()
    renderAt()
    await user.click(screen.getByRole('button', { name: /Slide 2: .*breaks down/ }))
  }

  it('states the problem TRACE solves before how it works', async () => {
    await breakdownSlide()
    const problem = screen.getByRole('region', { name: /the damage rarely stays local/ })
    expect(problem).toHaveTextContent('The quick fix can backfire')
    expect(problem).toHaveTextContent("TRACE's answer")
    const slides = screen.getAllByRole('button', { name: /^Slide \d+:/ }).map((b) => b.getAttribute('aria-label') ?? '')
    expect(slides.findIndex((l) => /breaks down/.test(l))).toBeGreaterThanOrEqual(0)
    expect(slides.findIndex((l) => /breaks down/.test(l))).toBeLessThan(
      slides.findIndex((l) => /How TRACE finds a fix/.test(l)),
    )
  })

  it('explains every code shown in the illustration', async () => {
    await breakdownSlide()
    expect(screen.getByRole('img', { name: /truck T-07 fails/ })).toBeInTheDocument()
    const terms = screen.getAllByRole('term').map((t) => t.textContent)
    expect(terms).toEqual(['T-07', 'L-12 · L-30 · L-14', 'North · X-dock', 'SH-21'])
  })
})
