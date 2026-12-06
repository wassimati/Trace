import { createBrowserRouter, type RouteObject } from 'react-router'
import { GuidedPage } from '@/features/guided/GuidedPage'
import { IncidentIntake } from '@/features/incident/IncidentIntake'
import { AiPage } from '@/features/ai/AiPage'
import { AccountPage } from '@/features/account/AccountPage'
import { DataPage } from '@/features/account/DataPage'
import { AcknowledgePage } from '@/features/decision/AcknowledgePage'
import { DecisionsPage } from '@/features/decision/DecisionsPage'
import { MembersPage } from '@/features/account/MembersPage'
import { NetworkPage } from '@/features/account/NetworkPage'
import { PracticeSignIn } from '@/features/account/PracticeSignIn'
import { DemoTour } from '@/features/overview/DemoTour'
import { OverviewPage } from '@/features/overview/OverviewPage'
import { AppShell } from './AppShell'
import { NotFound } from './NotFound'
import { RequireSignIn } from './RequireSignIn'
import { WorkspacePage } from './WorkspacePage'

/** Route table. Open to everyone: Home, the demo tour, sign-in and driver links. */
export const routes: RouteObject[] = [
  // a driver's link (/ack#<token>): a page of its own, without the app's menus. The token is
  // in the fragment, which browsers never send to a server (D-78). Old /ack/<token> links
  // reach the same page, which says they are no longer valid.
  { path: 'ack', element: <AcknowledgePage /> },
  { path: 'ack/*', element: <AcknowledgePage /> },
  {
    element: <AppShell />,
    children: [
      { index: true, element: <OverviewPage /> },
      { path: 'demo', element: <DemoTour /> },
      { path: 'account', element: <AccountPage /> },
      { path: 'account/try', element: <PracticeSignIn /> },
      {
        // everything below needs an account (practice mode counts)
        element: <RequireSignIn />,
        children: [
          { path: 'ai', element: <AiPage /> },
          { path: 'ai/:runId', element: <AiPage /> },
          { path: 'guided', element: <GuidedPage /> },
          { path: 'guided/:runId', element: <GuidedPage /> },
          { path: 'guided/:runId/:step', element: <GuidedPage /> },
          { path: 'incident', element: <IncidentIntake /> },
          { path: 'workspace', element: <WorkspacePage /> },
          { path: 'workspace/:runId', element: <WorkspacePage /> },
          { path: 'account/orgs/:orgId', element: <MembersPage /> },
          { path: 'account/orgs/:orgId/network', element: <NetworkPage /> },
          { path: 'account/orgs/:orgId/data', element: <DataPage /> },
          { path: 'account/orgs/:orgId/decisions', element: <DecisionsPage /> },
        ],
      },
      { path: '*', element: <NotFound /> },
    ],
  },
]

export const router = createBrowserRouter(routes)
