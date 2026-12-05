import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { startPractice } from '@/api/practice'
import { routes } from '@/app/router'
import type { RunView } from '@/api/types'
import health from '@/mocks/fixtures/health.json'
import runView from '@/mocks/fixtures/run_view_completed.json'
import world from '@/mocks/local/world_demo_mini.json'
import { setSessionId } from '@/state/session'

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
const notFound = () => json({ error: { code: 'NOT_FOUND', message: 'No benchmark results yet', details: {} } }, 404)

/** Hand-written test report (not engine output), shaped like GET /api/benchmarks/latest. */
const report = {
  run_id: '20261205T163043Z',
  origin: 'ENGINE',
  model: 'test-model',
  meta: {
    run_id: '20261205T163043Z',
    created_at: '2026-12-05T16:30:43+00:00',
    duration_ms: 1000,
    mode: 'HYBRID',
    engine_version: '9.9.9',
    app_version: '0.1.0',
    git_commit: 'abc1234',
    world_id: 'demo-mini',
    world_version: 1,
    case_count: 2,
    seed: null,
    search_budgets: {},
    python: '3.12',
  },
  cases: {
    demo: { no_action: { objective_eur: 300 }, greedy: { objective_eur: 160 }, search: { objective_eur: 50 }, search_expanded: { objective_eur: 50 }, llm: { objective_eur: 80 } },
    heldout_slow: { no_action: { objective_eur: 100 }, greedy: { result: 'no feasible plan' }, search: { objective_eur: 40 }, search_expanded: { objective_eur: 30 }, llm: { objective_eur: 40 } },
  },
  intake: { a: { ok: true }, b: { ok: true } },
}

function backend({ benchmark = true, run = runView as unknown }: { benchmark?: boolean; run?: unknown } = {}) {
  return vi.fn(async (url: string) => {
    if (url === '/api/health') return json(health)
    if (url === '/api/world') return json(world)
    if (url === '/api/benchmarks/latest') return benchmark ? json(report) : notFound()
    if (url === '/api/runs/run-x') return json(run)
    throw new Error(`unexpected ${url}`)
  })
}

beforeEach(() => {
  setSessionId('s_test') // reading a run is session-scoped
  sessionStorage.clear()
  startPractice('Dana Dispatcher') // the app needs a signed-in user; practice mode counts
  vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
})
afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('AiPage (TEN-09)', () => {
  it('shows the benchmark from the API with a sentence counted from it, and what is not claimed', async () => {
    vi.stubGlobal('fetch', backend())
    renderAt('/ai')
    expect(document.title).toBe('The AI, honestly · TRACE')
    const table = await screen.findByRole('table')
    const rows = within(table).getAllByRole('row')
    expect(rows[1]).toHaveTextContent('The demo breakdown€300€160€50 (cheapest)€50 (cheapest)€80')
    expect(rows[2]).toHaveTextContent('Slow(held out)€100no plan€40€30 (cheapest)€40')
        expect(
      screen.getByText(/Of the 2 test cases where both found a plan, the AI's best idea was cheaper than TRACE's search in 0, as cheap in 1 and more expensive in 1\./),
    ).toHaveTextContent('The AI never beat the search')
    expect(screen.getByText(/2 of 2 test reports were handled as expected/)).toBeInTheDocument()
    expect(screen.getByText(/Run 2026-12-05 · engine 9.9.9 · AI model test-model · 2 cases · commit abc1234/)).toBeInTheDocument()
    expect(screen.getByText('ENGINE')).toBeInTheDocument()
    const claims = screen.getByRole('region', { name: 'What we do not claim' })
    expect(claims).toHaveTextContent('A bigger search found a cheaper plan in 1 of 2 cases.')
    expect(claims).toHaveTextContent('Not "the AI finds better fixes"')
  })

  it('shows no numbers when no benchmark has been run', async () => {
    vi.stubGlobal('fetch', backend({ benchmark: false }))
    renderAt('/ai')
    expect(await screen.findByText('No benchmark results are available here yet, so no numbers are shown.')).toBeInTheDocument()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
    expect(screen.getByRole('main').textContent).not.toMatch(/€/)
  })

  it('never shows fixture numbers as a benchmark in mock mode', async () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'mock')
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('mock mode must not call fetch')))
    renderAt('/ai')
    expect(await screen.findByText('No benchmark results are available here yet, so no numbers are shown.')).toBeInTheDocument()
  })

  it('tells what the AI did in a run: each idea and the engine verdict', async () => {
    vi.stubGlobal('fetch', backend())
    renderAt('/ai/run-x')
    const ideas = await screen.findByRole('list', { name: 'AI ideas in this run' })
    const items = within(ideas).getAllByRole('listitem')
    expect(items).toHaveLength(1)
    expect(items[0]).toHaveTextContent('Truck T-05 (dry) replaces truck T-07 (refrigerated) on route L-12')
    expect(items[0]).toHaveTextContent('Thrown out by the engine: a cold shipment can only travel in a refrigerated truck')
    expect(screen.getByRole('link', { name: 'Back to your run' })).toHaveAttribute('href', '/guided/run-x/happened')
  })

  it('says when the AI was not asked, or was unavailable', async () => {
    const deterministic = { ...(runView as unknown as RunView), mode: 'DETERMINISTIC' }
    vi.stubGlobal('fetch', backend({ run: deterministic }))
    renderAt('/ai/run-x')
    expect(await screen.findByText(/You did not ask the AI for ideas in this run/)).toBeInTheDocument()
  })

  it('says when the AI was requested but unavailable', async () => {
    vi.stubGlobal('fetch', backend({ run: { ...(runView as unknown as RunView), llm_degraded: true } }))
    renderAt('/ai/run-x')
    expect(await screen.findByText(/it was not available/)).toBeInTheDocument()
  })
})
