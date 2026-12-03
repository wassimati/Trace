import { render, screen } from '@testing-library/react'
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
        ],
      },
    ],
    { initialEntries: [path] },
  )
  return render(<RouterProvider router={router} />)
}

describe('AppShell', () => {
  it('marks the current route in the main navigation', () => {
    renderAt('/')
    const nav = screen.getByRole('navigation', { name: 'Main' })
    expect(nav).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Overview' })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('link', { name: 'Workspace' })).not.toHaveAttribute('aria-current')
  })

  it('shows one clear message with the demo button when no run is open', async () => {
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

