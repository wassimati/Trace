/**
 * FE-06 interaction tests: whole screens wired together through the real client in mock mode
 * (labelled fixtures), with fast polling. These follow the demo checklist clicks.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { startPractice } from '@/api/practice'
import { mockReactFlowDom } from '@/features/graph/testing/reactFlowMock'
import type { RunTraceOptions } from '@/features/trace/useRunTrace'
import { setSessionId } from '@/state/session'
import { useWorkspace } from '@/state/workspace'
import { routes } from './router'

vi.mock('@/features/trace/useRunTrace', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/features/trace/useRunTrace')>()
  const fast = [5, 5, 5] // stable reference: the hook restarts when its options change
  return {
    ...actual,
    useRunTrace: (runId: string, options: RunTraceOptions = {}) =>
      actual.useRunTrace(runId, { ...options, pollMs: 15, retryDelaysMs: fast }),
  }
})

mockReactFlowDom()

// The graph is a lazy chunk in the app. Load it once up front: these tests are about the flow,
// not about how fast a cold worker can import react-flow under parallel load.
beforeAll(async () => {
  await import('@/features/graph/DependencyGraph')
})

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

const WAIT = { timeout: 5000 }
const TEST_TIMEOUT = 15_000

function renderApp(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return router
}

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

describe('demo flow (mock mode)', () => {
  it('T-07: incident → trace with the rejected LLM plan → Scenario Lab → proof card', async () => {
    const user = userEvent.setup()
    const router = renderApp('/incident')
    expect(document.title).toBe('Incident form · TRACE')

    await user.click(screen.getByRole('button', { name: 'Load demo incident' }))
    await user.click(screen.getByRole('radio', { name: /hybrid/i }))
    await user.click(screen.getByRole('button', { name: 'Analyse incident' }))

    expect(await screen.findByText('Run completed.', {}, WAIT)).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/workspace/run-0001')
    expect(document.title).toBe('Run run-0001 · TRACE')
    const rejected = screen.getByText('Plan rejected').closest('li')!
    expect(within(rejected).getByRole('note')).toHaveTextContent('REEFER_REQUIRED')

    await user.click(await screen.findByRole('button', { name: 'Compare in Scenario Lab' }))
    expect(document.activeElement).toBe(screen.getByRole('region', { name: 'Scenario Lab' }))
    const table = await screen.findByRole('table', { name: 'Scenario comparison' })
    expect(screen.getByRole('note', { name: 'Recommendation' })).toHaveTextContent('saves €3,235 vs no action')

    await user.click(within(table).getByRole('button', { name: /^LLM: T-05 replaces T-07/ }))
    const llmCard = screen.getByRole('article', { name: /Proof card: LLM: T-05/ })
    expect(llmCard).toHaveTextContent('Infeasible')
    expect(llmCard.textContent).not.toMatch(/€/)

    await user.click(within(table).getByRole('button', { name: /^Compound/ }))
    const card = screen.getByRole('article', { name: /Proof card: Compound/ })
    expect(await within(card).findByText('Hold L-30 for 15 min')).toBeInTheDocument()
    expect(within(card).getByRole('list', { name: 'Evidence ids' })).toHaveTextContent('ev-11ev-12ev-15')
  }, TEST_TIMEOUT)

  it('one selection drives Lab, proof card, graph, replay and evidence (Aya 2 store)', async () => {
    const user = userEvent.setup()
    renderApp('/incident')
    await user.click(screen.getByRole('button', { name: 'Load demo incident' }))
    await user.click(screen.getByRole('button', { name: 'Analyse incident' }))
    expect(await screen.findByText('Run completed.', {}, WAIT)).toBeInTheDocument()

    // Ranked: the recommended scenario is selected everywhere.
    const showing = await screen.findByTestId('showing')
    await vi.waitFor(() => expect(useWorkspace.getState().activeScenarioId).toBe('sc-03'))
    await vi.waitFor(() => expect(showing).toHaveTextContent('Compound: transfer SH-21, hold L-30, T-05 runs L-12'))
    expect(await within(showing).findByTestId('origin-badge')).toHaveTextContent('FIXTURE')
    expect(await screen.findByRole('region', { name: 'Dependency graph' })).toBeInTheDocument()
    expect(screen.getByRole('complementary', { name: 'Inspector' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Temporal replay' })).not.toHaveTextContent('Select a scenario')

    // Selecting in the Lab moves every panel (greedy's details: mocks/local, evaluated by the engine).
    const table = await screen.findByRole('table', { name: 'Scenario comparison' })
    await user.click(within(table).getByRole('button', { name: /^Greedy/ }))
    expect(useWorkspace.getState().activeScenarioId).toBe('sc-02')
    expect(screen.getByRole('article', { name: /Proof card: Greedy/ })).toBeInTheDocument()
    await vi.waitFor(() => expect(showing).toHaveTextContent('Greedy: T-02 replaces T-07 on L-12'))
    expect(screen.getByRole('region', { name: 'Temporal replay' })).not.toHaveTextContent('Select a scenario')
  }, TEST_TIMEOUT)

  it('ambiguous incident: clarification → answer → new run completes', async () => {
    const user = userEvent.setup()
    const router = renderApp('/incident')
    await user.type(screen.getByRole('textbox', { name: 'Incident description' }), 'The reefer at North broke down at 08:20')
    await user.click(screen.getByRole('button', { name: 'Analyse incident' }))

    const region = await screen.findByRole('region', { name: 'Clarification needed' }, WAIT)
    expect(router.state.location.pathname).toBe('/workspace/run-0002')
    expect(screen.getByText('No proof card yet')).toBeInTheDocument()
    expect(useWorkspace.getState().activeScenarioId).toBeNull() // a new run starts clean
    expect(within(region).getByRole('textbox')).toHaveValue('The reefer at North broke down at 08:20')

    await user.click(within(region).getByRole('radio', { name: 'T-07' }))
    await user.click(within(region).getByRole('button', { name: 'Start new run with this answer' }))
    expect(await screen.findByText('Run completed.', {}, WAIT)).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/workspace/run-0001')
    expect(screen.queryByRole('region', { name: 'Clarification needed' })).not.toBeInTheDocument()
  }, TEST_TIMEOUT)

  it('unknown run: trace and Scenario Lab show "Run not found", the proof card stays empty', async () => {
    renderApp('/workspace/run-nope')
    const trace = screen.getByRole('region', { name: 'Trace' })
    const lab = screen.getByRole('region', { name: 'Scenario Lab' })
    expect(await within(trace).findByRole('alert', {}, WAIT)).toHaveTextContent('Run not found')
    expect(await within(lab).findByRole('alert')).toHaveTextContent('Run not found')
    expect(within(screen.getByRole('region', { name: 'Proof card' })).getByText('No proof card yet')).toBeInTheDocument()
  }, TEST_TIMEOUT)

  it('unknown page: not found with a way back', async () => {
    renderApp('/nowhere')
    expect(screen.getByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to the overview' })).toHaveAttribute('href', '/overview')
  })
})
