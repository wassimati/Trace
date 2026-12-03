import { createBrowserRouter, type RouteObject } from 'react-router'
import { IncidentIntake } from '@/features/incident/IncidentIntake'
import { AppShell } from './AppShell'
import { FoundationPage } from './FoundationPage'
import { NotFound } from './NotFound'
import { WorkspacePage } from './WorkspacePage'

/** Route table. `/` is the foundation page until the Overview (FE-03) replaces it. */
export const routes: RouteObject[] = [
  {
    element: <AppShell />,
    children: [
      { index: true, element: <FoundationPage /> },
      { path: 'incident', element: <IncidentIntake /> },
      { path: 'workspace', element: <WorkspacePage /> },
      { path: 'workspace/:runId', element: <WorkspacePage /> },
      { path: '*', element: <NotFound /> },
    ],
  },
]

export const router = createBrowserRouter(routes)
