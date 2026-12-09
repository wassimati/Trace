import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setDemoMode } from '@/api/demoMode'
import { startPractice } from '@/api/practice'
import { routes } from '@/app/router'
import health from '@/mocks/fixtures/health.json'
import { setSessionId } from '@/state/session'
import { formatSimTime } from './demo'

function renderAt(path = '/overview') {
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
const card = (name: string) => screen.getByRole('region', { name })

beforeEach(() => {
  setSessionId(null)
  sessionStorage.clear()
  localStorage.clear()
  startPractice('Dana Dispatcher') // the app needs a signed-in user; practice mode counts
})
afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('Overview, demo mode (labelled sample data, no server)', () => {
  beforeEach(() => setDemoMode(true))

  it('shows the end result first: €3,300 at risk → €65 with TRACE, labelled as sample data', async () => {
    renderAt()
    expect(document.title).toBe('Overview · TRACE')
    expect(screen.getByRole('heading', { level: 1, name: 'Overview' })).toBeInTheDocument()
    const summary = await screen.findByRole('region', { name: "Today's disruption" })
    expect(summary).toHaveTextContent('€3,300 at risk')
    expect(summary).toHaveTextContent('€65 with TRACE')
    expect(summary).toHaveTextContent('98% less')
    expect(summary).toHaveTextContent('Sample data (not a live engine run)')
    expect(within(summary).getByText('4 of 4')).toBeInTheDocument()
    // every number has a label and a one-line explanation
    expect(summary).toHaveTextContent('Cost if nobody acts')
    expect(summary).toHaveTextContent('Late and missed deliveries, if we only wait for the repair.')
  })

  it('compares the three plans; the recommended one says so in words', async () => {
    renderAt()
    const plans = await screen.findByRole('region', { name: 'Plan comparison' })
    expect(plans).toHaveTextContent(/Do nothing\s*€3,300/)
    expect(plans).toHaveTextContent(/Quick fix\s*€1,660/)
    expect(plans).toHaveTextContent(/TRACE plan\s*Recommended\s*€65/)
    expect(within(plans).getByRole('link', { name: /Compare plans/ })).toHaveAttribute('href', '/plans')
  })

  it("the live incident lists what suffers if nobody acts, from the 'do nothing' results", async () => {
    renderAt()
    const incident = await screen.findByRole('region', { name: 'Live incident' })
    expect(incident).toHaveTextContent('broke down')
    expect(await within(incident).findByText(/SH-21/)).toBeInTheDocument()
    expect(incident).toHaveTextContent('cannot be delivered today')
    expect(incident).toHaveTextContent('arrives 50 min late')
    expect(within(incident).getByRole('link', { name: /Walk through this incident/ })).toHaveAttribute('href', '/report')
  })

  it('the cost chart can hide a plan and has a table with the same numbers', async () => {
    renderAt()
    const chart = await screen.findByRole('region', { name: 'Disruption cost over the day' })
    const doNothing = within(chart).getByRole('button', { name: 'Do nothing' })
    expect(doNothing).toHaveAttribute('aria-pressed', 'true')
    await userEvent.click(doNothing)
    expect(doNothing).toHaveAttribute('aria-pressed', 'false')
    const table = within(chart).getByRole('table', { name: 'Cost of each plan over the day' })
    const lastRow = within(table).getAllByRole('row').at(-1)!
    expect(lastRow).toHaveTextContent('€3,300€1,660€65')
  })

  it('the map has buttons for places and trucks; choosing one shows its details', async () => {
    renderAt()
    const map = await screen.findByRole('region', { name: 'Network' })
    expect(map).toHaveTextContent('Schematic, not to scale.')
    await userEvent.click(within(map).getByRole('button', { name: 'Truck T-07, broken down' }))
    expect(within(map).getByRole('region', { name: 'Selected on the map' })).toHaveTextContent('Broken down: waiting for the repair.')
    await userEvent.click(within(map).getByRole('button', { name: /South Hub/ }))
    expect(within(map).getByRole('region', { name: 'Selected on the map' })).toHaveTextContent('South Hub (hub)')
    await userEvent.click(within(map).getByRole('button', { name: 'Close details' }))
    expect(within(map).queryByRole('region', { name: 'Selected on the map' })).not.toBeInTheDocument()
  })

  it('lists the fleet with the broken truck first, in words', async () => {
    renderAt()
    const fleet = await screen.findByRole('region', { name: 'Active fleet' })
    const rows = within(fleet).getAllByRole('listitem')
    expect(rows).toHaveLength(5)
    expect(rows[0]).toHaveTextContent('T-07')
    expect(rows[0]).toHaveTextContent('Broken down')
    expect(fleet).toHaveTextContent('Spare')
  })

  it('says that no server is used, instead of a server status', () => {
    renderAt()
    expect(card('System status')).toHaveTextContent('Demo mode: no server is used.')
  })
})

describe('Overview, real server', () => {
  beforeEach(() => vi.stubEnv('VITE_TRACE_DATA_MODE', 'api'))

  it('shows one quiet system status line from /api/health', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => (url === '/api/health' ? json(health) : json({ error: { code: 'NOT_IMPLEMENTED', message: 'x' } }, 501))),
    )
    renderAt()
    const status = card('System status')
    expect(await within(status).findByText('Engine not ready')).toBeInTheDocument()
    expect(status).toHaveTextContent('AI off')
  })

  it('when the backend is unreachable, says so and offers a retry and demo mode', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('fetch failed')))
    renderAt()
    // each card has its own error state; the first one is today's disruption
    const alerts = await screen.findAllByRole('alert', {}, { timeout: 5000 })
    const alert = alerts.find((a) => a.textContent?.includes("Could not load today's disruption"))!
    expect(alert).toBeDefined()
    expect(alert).toHaveTextContent('Turn on demo mode')
    expect(within(alert).getByRole('button', { name: /Retry|Try again/ })).toBeInTheDocument()
    expect(await screen.findByText('Backend unreachable')).toBeInTheDocument()
  })
})

describe('formatSimTime', () => {
  it('formats minutes from 00:00', () => {
    expect(formatSimTime(500)).toBe('08:20')
    expect(formatSimTime(810)).toBe('13:30')
  })
})
