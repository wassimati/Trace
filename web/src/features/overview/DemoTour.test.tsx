import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { routes } from '@/app/router'
import { setSessionId } from '@/state/session'

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

function renderAt(path = '/demo') {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return router
}

const title = () => screen.getByRole('heading', { level: 1 })

beforeEach(() => {
  vi.stubEnv('VITE_TRACE_DATA_MODE', 'mock')
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('mock mode must not call fetch')))
  if (!('ResizeObserver' in globalThis)) vi.stubGlobal('ResizeObserver', ResizeObserverStub)
  setSessionId(null)
  sessionStorage.clear()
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
