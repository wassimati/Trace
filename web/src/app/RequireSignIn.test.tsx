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

describe('like most SaaS: a welcome page, then sign in, then the app', () => {
  it.each(['/overview', '/demo', '/guided', '/workspace', '/ai', '/incident', '/account', '/account/orgs/x/network'])(
    '%s sends a signed-out visitor to sign in',
    async (path) => {
      const router = renderAt(path)
      expect(await screen.findByText('Sign in first to use TRACE.')).toBeInTheDocument()
      expect(router.state.location.pathname).toBe('/signin')
    },
  )

  it('the welcome page and sign-in stay open; "Get started" leads to sign-in', async () => {
    const router = renderAt('/')
    expect(screen.getByRole('heading', { level: 1, name: /When a delivery truck breaks down/ })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('link', { name: /Get started/ }))
    expect(router.state.location.pathname).toBe('/signin')
    expect(await screen.findByRole('link', { name: /Sign in with your company account/ })).toHaveAttribute(
      'href',
      '/api/v2/auth/login',
    )
    expect(screen.queryByRole('navigation', { name: 'Main' })).not.toBeInTheDocument() // no app menu before sign-in
  })

  it('a driver link stays open (drivers have no account)', async () => {
    renderAt('/ack#ack.token')
    expect(await screen.findByRole('button', { name: 'I got it' })).toBeInTheDocument()
  })

  it('after signing in, the visitor lands on the overview, or comes back to the page they wanted', async () => {
    let router = renderAt('/signin')
    await userEvent.click(await screen.findByRole('button', { name: /^Sign in as Dana/ }))
    await vi.waitFor(() => expect(router.state.location.pathname).toBe('/overview'))
    router.dispose()
    sessionStorage.clear()

    router = renderAt('/workspace')
    await userEvent.click(await screen.findByRole('button', { name: /^Sign in as Dana/ }))
    await vi.waitFor(() => expect(router.state.location.pathname).toBe('/workspace'))
  })
})
