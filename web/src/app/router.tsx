import { createBrowserRouter } from 'react-router'
import { AppShell } from './AppShell'
import { FoundationPage } from './FoundationPage'
import { NotFound } from './NotFound'
import { WorkspacePage } from './WorkspacePage'

/** Route table. `/` is the foundation page until the Overview (FE-03) replaces it. */
export const router = createBrowserRouter([
  {
    element: <AppShell />,
    children: [
      { index: true, element: <FoundationPage /> },
      { path: 'workspace', element: <WorkspacePage /> },
      { path: '*', element: <NotFound /> },
    ],
  },
])
