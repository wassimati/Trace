import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { routes } from './router'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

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

beforeEach(() => {
  sessionStorage.clear()
  vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
  // not signed in: the server answers 401 to /api/v2/me; other calls are not part of this test
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) =>
      url === '/api/v2/me' ? json({ error: { code: 'UNAUTHORIZED', message: 'no session' } }, 401) : json({}, 404),
    ),
  )
})
afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('sign-in is needed to use TRACE; only the demo is open', () => {
  it.each(['/guided', '/workspace', '/ai', '/incident', '/account/orgs/x/network'])(
    '%s sends a signed-out visitor to sign in',
    async (path) => {
      const router = renderAt(path)
      expect(await screen.findByText(/Sign in first to use TRACE/)).toBeInTheDocument()
      expect(router.state.location.pathname).toBe('/account')
    },
  )

  it('Home, the demo tour and the sign-in pages stay open', async () => {
    for (const path of ['/', '/demo', '/account/try']) {
      const router = renderAt(path)
      expect(router.state.location.pathname).toBe(path)
      expect(screen.queryByText(/Sign in first to use TRACE/)).not.toBeInTheDocument()
      router.dispose()
    }
  })

  it('a driver link stays open (drivers have no account)', async () => {
    renderAt('/ack/ack.token')
    expect(await screen.findByRole('button', { name: 'I got it' })).toBeInTheDocument()
  })

  it('after signing in with sample data, the visitor comes back to the page they wanted', async () => {
    const router = renderAt('/workspace')
    await userEvent.click(await screen.findByRole('link', { name: /Try it with sample data/ }))
    await userEvent.click(await screen.findByRole('button', { name: /^Sign in as Dana/ }))
    await vi.waitFor(() => expect(router.state.location.pathname).toBe('/workspace'))
  })
})
