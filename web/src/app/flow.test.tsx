/**
 * FE-06 interaction tests: whole screens wired together through the real client in mock mode
 * (labelled fixtures), with fast polling. These follow the demo checklist clicks.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { RunTraceOptions } from '@/features/trace/useRunTrace'
import { setSessionId } from '@/state/session'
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
  vi.stubGlobal('ResizeObserver', ResizeObserverStub)
  setSessionId(null)
  sessionStorage.clear()
})
afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('demo flow (mock mode)', () => {
  it('T-07: incident → trace with the rejected LLM plan → Scenario Lab → proof card', async () => {
    const user = userEvent.setup()
    const router = renderApp('/incident')
    expect(document.title).toBe('New incident · TRACE')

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

    await user.click(within(table).getByRole('button', { name: /^LLM/ }))
    const llmCard = screen.getByRole('article', { name: /Proof card: LLM/ })
    expect(llmCard).toHaveTextContent('Infeasible')
    expect(llmCard.textContent).not.toMatch(/€/)

    await user.click(within(table).getByRole('button', { name: /^Compound/ }))
    const card = screen.getByRole('article', { name: /Proof card: Compound/ })
    expect(await within(card).findByText('Hold L-30 for 15 min')).toBeInTheDocument()
    expect(within(card).getByRole('list', { name: 'Evidence ids' })).toHaveTextContent('ev-11ev-12ev-15')
  }, TEST_TIMEOUT)

  it('ambiguous incident: clarification → answer → new run completes', async () => {
    const user = userEvent.setup()
    const router = renderApp('/incident')
    await user.type(screen.getByRole('textbox', { name: 'Incident description' }), 'The reefer at North broke down at 08:20')
    await user.click(screen.getByRole('button', { name: 'Analyse incident' }))

    const region = await screen.findByRole('region', { name: 'Clarification needed' }, WAIT)
    expect(router.state.location.pathname).toBe('/workspace/run-0002')
    expect(screen.getByText('No proof card yet')).toBeInTheDocument()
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
    expect(screen.getByRole('link', { name: 'Back to overview' })).toHaveAttribute('href', '/')
  })
})
