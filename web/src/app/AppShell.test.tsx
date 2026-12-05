import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { describe, expect, it } from 'vitest'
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
})

