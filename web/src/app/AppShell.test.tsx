import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, within } from '@testing-library/react'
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
          { path: 'overview', element: <h1>Overview page</h1> },
          { path: 'workspace', element: <WorkspacePage /> },
          { path: 'workspace/:runId', element: <h1>Workspace of a run</h1> },
          { path: 'guided/:runId/:step', element: <h1>Guided step</h1> },
          { path: 'account/orgs/:orgId', element: <h1>Members</h1> },
          { path: 'account/orgs/:orgId/data', element: <h1>Data</h1> },
          { path: 'account/orgs/:orgId/network', element: <h1>Network</h1> },
          { path: 'fleet', element: <h1>Fleet page</h1> },
          { path: 'report', element: <h1>Report page</h1> },
          { path: 'impact/:runId?', element: <h1>Impact page</h1> },
          { path: 'proof/:runId?', element: <h1>Proof page</h1> },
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
  localStorage.clear()
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('AppShell', () => {
  it('shows every page in the main navigation, with no hidden screens', () => {
    renderAt('/overview')
    const nav = screen.getByRole('navigation', { name: 'Main' })
    const href = (name: string) => within(nav).getByRole('link', { name }).getAttribute('href')
    expect(within(nav).getByRole('link', { name: 'Overview' })).toHaveAttribute('aria-current', 'page')
    expect(
      ['Decisions', 'Resilience', 'Network & fleet', 'AI transparency', 'Data', 'Team & roles', 'Product tour'].map(href),
    ).toEqual(['/decisions', '/resilience', '/fleet', '/ai', '/data', '/account', '/demo'])
    // grouped like the product: operations, intelligence, workspace
    expect(within(nav).getAllByText(/^(Operations|Intelligence|Workspace)$/).map((e) => e.textContent)).toEqual([
      'Operations',
      'Intelligence',
      'Workspace',
    ])
    expect(screen.getByText('Semicolon Logistics (fictional)')).toBeInTheDocument()
  })

  it('highlights the entry of the organization page that is open, not "Team & roles"', () => {
    renderAt('/account/orgs/o-1/data')
    const nav = screen.getByRole('navigation', { name: 'Main' })
    expect(within(nav).getByRole('link', { name: 'Data' })).toHaveAttribute('aria-current', 'page')
    expect(within(nav).getByRole('link', { name: 'Team & roles' })).not.toHaveAttribute('aria-current')
  })

  it('highlights Network & fleet on every tab of the network page, and only that entry', () => {
    renderAt('/account/orgs/o-1/network?tab=vehicles')
    const nav = screen.getByRole('navigation', { name: 'Main' })
    expect(within(nav).getByRole('link', { name: 'Network & fleet' })).toHaveAttribute('aria-current', 'page')
    expect(within(nav).getAllByRole('link').filter((l) => l.getAttribute('aria-current'))).toHaveLength(1)
    // the top bar says where you are
    expect(screen.getByRole('banner')).toHaveTextContent('Operations/Network & fleet')
  })

  it('the top bar has one primary action, "Report incident", and no stepper outside an incident', () => {
    renderAt('/overview')
    const banner = screen.getByRole('banner')
    expect(within(banner).getByRole('link', { name: 'Report incident' })).toHaveAttribute('href', '/report')
    expect(screen.queryByRole('navigation', { name: 'Incident steps' })).not.toBeInTheDocument()
  })

  it('during an incident the stepper shows where you are; later steps open only once there is a run', () => {
    renderAt('/report')
    let steps = screen.getByRole('navigation', { name: 'Incident steps' })
    expect(within(steps).getByText('Report incident').closest('[aria-current]')).toHaveAttribute('aria-current', 'step')
    expect(within(steps).queryByRole('link', { name: /See the impact/ })).not.toBeInTheDocument() // no run yet
    cleanup()

    renderAt('/proof/run-0001')
    steps = screen.getByRole('navigation', { name: 'Incident steps' })
    expect(within(steps).getByRole('link', { name: /See the impact/ })).toHaveAttribute('href', '/impact/run-0001')
    expect(within(steps).getByRole('link', { name: /Report incident/ })).toHaveTextContent('(done)')
    expect(within(steps).getByText('Approve & proof').closest('[aria-current]')).toHaveAttribute('aria-current', 'step')
  })

  it('demo mode is a labelled switch; while on, every screen says the data is sample data', async () => {
    renderAt('/overview')
    const toggle = screen.getByRole('switch', { name: /Demo mode/ })
    expect(toggle).toHaveAttribute('aria-checked', 'false')
    expect(screen.queryByText(/sample data from the playbook/)).not.toBeInTheDocument()
    await userEvent.click(toggle)
    expect(toggle).toHaveAttribute('aria-checked', 'true')
    expect(screen.getByRole('status')).toHaveTextContent('Demo mode: sample data from the playbook')
    expect(localStorage.getItem('trace.demoMode')).toBe('on') // remembered
    await userEvent.click(screen.getByRole('button', { name: 'Turn off' }))
    expect(toggle).toHaveAttribute('aria-checked', 'false')
  })

  it('offers a skip link to the main content as the first focusable element', async () => {
    renderAt('/overview')
    await userEvent.tab()
    const skip = screen.getByRole('link', { name: 'Skip to main content' })
    expect(skip).toHaveFocus()
    expect(skip).toHaveAttribute('href', '#main')
    expect(screen.getByRole('main')).toHaveAttribute('id', 'main')
  })

  it('signed out, the header keeps the fictional demo company (v1 demo unaffected)', async () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ error: { code: 'UNAUTHORIZED', message: 'x' } }), { status: 401 })))
    renderAt('/overview')
    expect(await screen.findByText('Semicolon Logistics (fictional)')).toBeInTheDocument()
  })

  it('signed in, the header shows who you are and the organization you opened last', async () => {
    startPractice('Dana Dispatcher')
    const first = practiceApi.createOrg('North Freight')
    const second = practiceApi.createOrg('South Freight') // newest is listed first
    renderAt(`/account/orgs/${first.org_id}`)
    const badge = await screen.findByRole('link', { name: /North Freight/ })
    expect(badge).toHaveTextContent('Dana Dispatcher · North Freight · Admin (practice)')
    expect(badge).toHaveAttribute('href', `/account/orgs/${first.org_id}`)
    expect(second.name).toBe('South Freight')
    await userEvent.click(within(screen.getByRole('navigation', { name: 'Main' })).getByRole('link', { name: 'Overview' }))
    expect(screen.getByRole('link', { name: /Dana Dispatcher/ })).toHaveTextContent('North Freight')
  })

  it('on a small screen the same menu opens from the top bar and closes after choosing a page', async () => {
    renderAt('/overview')
    await userEvent.click(screen.getByRole('button', { name: 'Open menu' }))
    const menu = screen.getByRole('dialog', { name: 'Menu' })
    await userEvent.click(within(menu).getByRole('link', { name: 'Network & fleet' }))
    expect(screen.queryByRole('dialog', { name: 'Menu' })).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1, name: 'Fleet page' })).toBeInTheDocument()
  })
})
