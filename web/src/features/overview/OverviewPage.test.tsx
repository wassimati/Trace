import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { startPractice } from '@/api/practice'
import { routes } from '@/app/router'
import health from '@/mocks/fixtures/health.json'
import { setSessionId } from '@/state/session'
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

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const healthOnly = () =>
  vi.fn(async (url: string) =>
    url === '/api/health'
      ? json(health)
      : json({ error: { code: 'NOT_IMPLEMENTED', message: 'Planned', details: {} } }, 501),
  )
/** The page's own "Report a breakdown" button (the menu has a link with the same name). */
const reportButton = () => screen.getByRole('main').querySelector<HTMLAnchorElement>('a[href="/guided"]')!

beforeEach(() => {
  setSessionId(null)
  sessionStorage.clear()
  startPractice('Dana Dispatcher') // the app needs a signed-in user; practice mode counts
  vi.stubGlobal('ResizeObserver', ResizeObserverStub)
})
afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('Home', () => {
  it('welcomes with one sentence and two ways to start, nothing else to read', () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
    const fetchMock = healthOnly()
    vi.stubGlobal('fetch', fetchMock)
    renderAt()
    expect(document.title).toBe('Home · TRACE')
    expect(screen.getByText('Welcome to TRACE')).toBeInTheDocument()
    expect(
      screen.getByRole('heading', { level: 1, name: 'When a truck breaks down, find the best fix in seconds.' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Start the 1-minute demo/ })).toHaveAttribute('href', '/demo')
    expect(reportButton()).toHaveTextContent('Report a breakdown')
    // The details live in the demo: no extra sections, no numbers, no demo run started here.
    expect(screen.getAllByRole('heading')).toHaveLength(1)
    expect(screen.getByRole('main').textContent).not.toMatch(/€/)
    expect(fetchMock.mock.calls.some(([url]) => url === '/api/runs')).toBe(false)
  })

  it('"Start the 1-minute demo" opens the demo', async () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'mock')
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('mock mode must not call fetch')))
    const router = renderAt()
    await userEvent.click(screen.getByRole('link', { name: /Start the 1-minute demo/ }))
    expect(router.state.location.pathname).toBe('/demo')
    expect(screen.getByRole('heading', { level: 1, name: 'What TRACE does' })).toBeInTheDocument()
  })

  it('"Report a breakdown" opens the page to declare it, ready to write, with AI ideas off', async () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'mock')
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('mock mode must not call fetch')))
    const router = renderAt()
    await userEvent.click(reportButton())
    expect(router.state.location.pathname).toBe('/guided')
    expect(screen.getByRole('heading', { level: 1, name: 'Report a breakdown' })).toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: 'Describe the truck breakdown' })).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: /Also ask the AI for ideas/ })).not.toBeChecked()
  })

  it('shows one quiet system status line from /api/health', async () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
    vi.stubGlobal('fetch', healthOnly())
    renderAt()
    const status = screen.getByRole('region', { name: 'System status' })
    expect(await screen.findByText('Engine not ready')).toBeInTheDocument()
    expect(status).toHaveTextContent('AI off')
    expect(status).toHaveTextContent('Agents not ready')
  })

  it('says when the backend is unreachable', async () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('fetch failed')))
    renderAt()
    expect(await screen.findByText('Backend unreachable')).toBeInTheDocument()
  })

  it('has a reduced-motion-safe illustration with a text alternative', () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
    vi.stubGlobal('fetch', healthOnly())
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
