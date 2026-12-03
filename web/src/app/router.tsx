import { createBrowserRouter } from 'react-router'
import { AppShell } from './AppShell'
import { FoundationPage } from './FoundationPage'
import { NotFound } from './NotFound'

/** Route table. Owner: Aya 1 (FE-01) adds overview, incident and workspace routes. */
export const router = createBrowserRouter([
  {
    element: <AppShell />,
    children: [
      { index: true, element: <FoundationPage /> },
      { path: '*', element: <NotFound /> },
    ],
  },
])
