import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import health from '@/mocks/fixtures/health.json'
import { FoundationPage } from './FoundationPage'

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <FoundationPage />
    </QueryClientProvider>,
  )
}

afterEach(() => vi.unstubAllGlobals())

describe('FoundationPage', () => {
  it('shows backend health from /api/health', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(health), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    renderPage()
    expect(screen.getByRole('heading', { name: 'TRACE' })).toBeInTheDocument()
    expect(await screen.findByText('Backend reachable')).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith('/api/health', expect.anything())
  })

  it('shows an explicit error when the backend is down', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('fetch failed')))
    renderPage()
    expect(await screen.findByText(/Backend unreachable/)).toBeInTheDocument()
  })
})
