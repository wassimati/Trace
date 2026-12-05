import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, describe, expect, it } from 'vitest'
import { isExpertView, setExpertView } from '@/state/viewMode'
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
        ],
      },
    ],
    { initialEntries: [path] },
  )
  render(<RouterProvider router={router} />)
  return router
}

afterEach(() => setExpertView(false))

describe('AppShell', () => {
  it('marks the current route in the main navigation', () => {
    renderAt('/')
    const nav = screen.getByRole('navigation', { name: 'Main' })
    expect(nav).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Overview' })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('link', { name: 'Demo' })).toHaveAttribute('href', '/demo')
    expect(screen.getByRole('link', { name: 'Handle an incident' })).toHaveAttribute('href', '/guided')
    expect(screen.getByText('Semicolon Logistics (fictional)')).toBeInTheDocument()
  })

  it('shows the technical screens in the navigation only in Technical view', async () => {
    renderAt('/')
    const toggle = screen.getByRole('switch', { name: 'Technical view' })
    expect(toggle).toHaveAttribute('aria-checked', 'false')
    expect(screen.queryByRole('link', { name: 'Workspace' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Incident form' })).not.toBeInTheDocument()
    await userEvent.click(toggle)
    expect(toggle).toHaveAttribute('aria-checked', 'true')
    expect(isExpertView()).toBe(true)
    expect(screen.getByRole('link', { name: 'Workspace' })).not.toHaveAttribute('aria-current')
    expect(screen.getByRole('link', { name: 'Incident form' })).toBeInTheDocument()
  })

  it('keeps the open run when switching between the guided steps and the workspace', async () => {
    const router = renderAt('/guided/run-1/fixes')
    await userEvent.click(screen.getByRole('switch', { name: 'Technical view' }))
    expect(router.state.location.pathname).toBe('/workspace/run-1')
    await userEvent.click(screen.getByRole('switch', { name: 'Technical view' }))
    expect(router.state.location.pathname).toBe('/guided/run-1/happened')
  })

  it('shows one clear message with the demo button when no run is open', async () => {
    setExpertView(true)
    renderAt('/')
    await userEvent.click(screen.getByRole('link', { name: 'Workspace' }))
    expect(screen.getByRole('heading', { level: 1, name: 'No run open' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Load the demo incident/ })).toHaveAttribute('href', '/incident')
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
})

