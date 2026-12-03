import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiRequestError, getWorldGraph } from '@/api/client'
import { setSessionId } from '@/state/session'
import { WorkspacePage } from './WorkspacePage'

vi.mock('@/api/client', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api/client')>()),
  getWorldGraph: vi.fn(),
}))

beforeEach(() => {
  vi.stubEnv('VITE_TRACE_DATA_MODE', 'mock')
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('mock mode must not call fetch')))
  setSessionId(null)
})
afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('WorkspacePage', () => {
  it('says the network view is unavailable while GET /api/world/graph answers 501', async () => {
    vi.mocked(getWorldGraph).mockRejectedValue(new ApiRequestError(501, 'NOT_IMPLEMENTED', 'Planned'))
    const router = createMemoryRouter([{ path: '/workspace/:runId', element: <WorkspacePage /> }], {
      initialEntries: ['/workspace/run-0001'],
    })
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    )
    const network = await screen.findByRole('region', { name: 'Network' })
    expect(await within(network).findByText('Network view unavailable')).toBeInTheDocument()
    expect(network).toHaveTextContent('GET /api/world/graph')
    expect(screen.getByRole('region', { name: 'Inspector' })).toHaveTextContent('needs the network graph')
  })
})
