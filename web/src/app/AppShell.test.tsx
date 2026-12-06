import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { startPractice, practiceApi } from '@/api/practice'
import { AppShell } from './AppShell'
import { WorkspacePage } from './WorkspacePage'

function renderAt(path: string) {
  const router = createMemoryRouter(
    [
      {
        element: <AppShell />,
        children: [
          { index: true, element: <h1>Overview page</h1> },
          { path: 'workspace', element: <WorkspacePage /> },
          { path: 'workspace/:runId', element: <h1>Workspace of a run</h1> },
          { path: 'guided/:runId/:step', element: <h1>Guided step</h1> },
          { path: 'account/orgs/:orgId', element: <h1>Members</h1> },
        ],
      },
    ],
    { initialEntries: [path] },
  )
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return router
}

afterEach(() => {
  sessionStorage.clear()
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('AppShell', () => {
  it('shows every page in the main navigation, with no hidden screens', () => {
    renderAt('/')
    const nav = screen.getByRole('navigation', { name: 'Main' })
    expect(nav).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Home' })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('link', { name: 'Demo' })).toHaveAttribute('href', '/demo')
    expect(screen.getByRole('link', { name: 'Report a breakdown' })).toHaveAttribute('href', '/guided')
    expect(screen.getByRole('link', { name: 'Workspace' })).toHaveAttribute('href', '/workspace')
    expect(screen.getByRole('link', { name: 'Your team' })).toHaveAttribute('href', '/account')
    expect(screen.queryByRole('switch')).not.toBeInTheDocument()
    expect(screen.getByText('Semicolon Logistics (fictional)')).toBeInTheDocument()
  })

  it('shows one clear message pointing to "Report a breakdown" when no run is open', async () => {
    renderAt('/')
    await userEvent.click(screen.getByRole('link', { name: 'Workspace' }))
    expect(screen.getByRole('heading', { level: 1, name: 'No run open' })).toBeInTheDocument()
    const main = screen.getByRole('main')
    expect(within(main).getByRole('link', { name: /Report a breakdown/ })).toHaveAttribute('href', '/guided')
    expect(within(main).getByRole('link', { name: 'Try the demo breakdown' })).toHaveAttribute('href', '/guided')
    for (const region of ['Trace', 'Network', 'Scenario Lab', 'Inspector']) {
      expect(screen.queryByRole('region', { name: region })).not.toBeInTheDocument()
    }
    expect(screen.getByRole('link', { name: 'Workspace' })).toHaveAttribute('aria-current', 'page')
  })

  it('offers a skip link to the main content as the first focusable element', async () => {
    renderAt('/')
    await userEvent.tab()
    const skip = screen.getByRole('link', { name: 'Skip to main content' })
    expect(skip).toHaveFocus()
    expect(skip).toHaveAttribute('href', '#main')
    expect(screen.getByRole('main')).toHaveAttribute('id', 'main')
  })

  it('signed out, the header keeps the fictional demo company (v1 demo unaffected)', async () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ error: { code: 'UNAUTHORIZED', message: 'x' } }), { status: 401 })))
    renderAt('/')
    expect(await screen.findByText('Semicolon Logistics (fictional)')).toBeInTheDocument()
  })

  it('signed in, the header shows who you are and the organization you opened last', async () => {
    startPractice('Dana Dispatcher')
    const first = practiceApi.createOrg('North Freight')
    const second = practiceApi.createOrg('South Freight') // newest is listed first
    renderAt(`/account/orgs/${first.org_id}`)
    const badge = await screen.findByRole('link', { name: /North Freight/ })
    expect(badge).toHaveTextContent('Dana Dispatcher · North Freight (practice)')
    expect(badge).toHaveAttribute('href', `/account/orgs/${first.org_id}`)
    expect(second.name).toBe('South Freight')
    await userEvent.click(screen.getByRole('link', { name: 'Home' }))
    expect(screen.getByRole('link', { name: /Dana Dispatcher/ })).toHaveTextContent('North Freight')
  })

  it('on a small screen the same menu opens from the top bar and closes after choosing a page', async () => {
    renderAt('/')
    await userEvent.click(screen.getByRole('button', { name: 'Open menu' }))
    const menu = screen.getByRole('dialog', { name: 'Menu' })
    await userEvent.click(within(menu).getByRole('link', { name: 'Workspace' }))
    expect(screen.queryByRole('dialog', { name: 'Menu' })).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1, name: 'No run open' })).toBeInTheDocument()
  })
})
