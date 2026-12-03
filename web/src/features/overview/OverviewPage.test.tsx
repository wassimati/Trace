import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { routes } from '@/app/router'
import health from '@/mocks/fixtures/health.json'
import runView from '@/mocks/fixtures/run_view_completed.json'
import { setSessionId } from '@/state/session'
import { formatEur } from '@/features/trace/eventDisplay'
import { formatSimTime } from './demo'

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

function renderAt(path = '/') {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return router
}

const healthResponse = () => new Response(JSON.stringify(health), { status: 200, headers: { 'Content-Type': 'application/json' } })

beforeEach(() => {
  setSessionId(null)
  vi.stubGlobal('ResizeObserver', ResizeObserverStub)
})
afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('Overview', () => {
  it('tells the story without numbers in api mode, where no engine run provides them', async () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(healthResponse()))
    renderAt()
    expect(screen.getByRole('heading', { level: 1, name: 'See the chain reaction. Stop it before it spreads.' })).toBeInTheDocument()
    expect(screen.getByText(/Reefer truck/)).toHaveTextContent('Reefer truck T-07 fails its refrigeration check at 08:20')
    expect(await screen.findByText(/Doing nothing makes a critical cold shipment miss its delivery/)).toBeInTheDocument()
    expect(document.querySelector('main')!.textContent).not.toMatch(/€/)
    expect(document.title).toBe('Overview · TRACE')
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
    expect(screen.getByText('FIXTURE')).toBeInTheDocument()
    expect(screen.getByText(/not engine output/)).toBeInTheDocument()
  })

  it('shows one system status line from /api/health', async () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(healthResponse()))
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
  })

  it('"Try the demo incident" opens New incident with the demo loaded and Hybrid selected', async () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(healthResponse()))
    const router = renderAt()
    await userEvent.click(screen.getByRole('link', { name: /Try the demo incident/ }))
    expect(router.state.location.pathname).toBe('/incident')
    expect(screen.getByRole('textbox', { name: 'Incident description' })).toHaveValue(
      'T-07 failed its pre-departure refrigeration check at 08:20. Repair needs about 90 minutes.',
    )
    expect(screen.getByRole('radio', { name: /hybrid/i })).toBeChecked()
  })

  it('has a reduced-motion-safe illustration with a text alternative', () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(healthResponse()))
    renderAt()
    expect(screen.getByRole('img', { name: /truck T-07 fails/ })).toBeInTheDocument()
  })
})

describe('formatSimTime', () => {
  it('formats minutes from 00:00', () => {
    expect(formatSimTime(500)).toBe('08:20')
    expect(formatSimTime(810)).toBe('13:30')
  })
})
