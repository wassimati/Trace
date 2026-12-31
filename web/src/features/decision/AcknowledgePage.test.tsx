import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { routes } from '@/app/router'

const TOKEN = 'ack.abcDEF123_-xyz'
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

function renderLink(entry = `/ack#${TOKEN}`) {
  const router = createMemoryRouter(routes, { initialEntries: [entry] })
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
}

beforeEach(() => vi.stubEnv('VITE_TRACE_DATA_MODE', 'api'))
afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('Driver acknowledgement page (TEN-08)', () => {
  it('records nothing on opening; pressing the button confirms', async () => {
    const fetch = vi.fn(async () => json({ acknowledged: true, at: '2026-12-05T08:30:00Z' }))
    vi.stubGlobal('fetch', fetch)
    renderLink()
    const button = await screen.findByRole('button', { name: 'I got it' })
    expect(fetch).not.toHaveBeenCalled()
    await userEvent.click(button)
    expect(await screen.findByRole('status')).toHaveTextContent('Thank you')
    // the token travels in the body, never in the URL path (D-78)
    expect(fetch).toHaveBeenCalledWith(
      '/api/v2/acknowledgements',
      expect.objectContaining({ method: 'POST', body: JSON.stringify({ token: TOKEN }) }),
    )
  })

  it.each([['/ack'], [`/ack/${TOKEN}`]])('%s (no token after #) shows no button and sends nothing', async (entry) => {
    const fetch = vi.fn()
    vi.stubGlobal('fetch', fetch)
    renderLink(entry)
    expect(await screen.findByRole('alert')).toHaveTextContent('Ask your planner for a new one')
    expect(screen.queryByRole('button', { name: 'I got it' })).not.toBeInTheDocument()
    expect(fetch).not.toHaveBeenCalled()
  })

  it.each([
    [410, 'GONE', 'This link has expired or was cancelled'],
    [404, 'NOT_FOUND', 'This link is not valid'],
    [429, 'RATE_LIMITED', 'Too many tries'],
  ])('a %i answer says so plainly', async (status, code, text) => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ error: { code, message: 'x' } }, status)))
    renderLink()
    await userEvent.click(await screen.findByRole('button', { name: 'I got it' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(text)
  })
})
