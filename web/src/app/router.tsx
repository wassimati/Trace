import { createBrowserRouter, Navigate, type RouteObject } from 'react-router'
import { GuidedPage } from '@/features/guided/GuidedPage'
import { IncidentIntake } from '@/features/incident/IncidentIntake'
import { AiPage } from '@/features/ai/AiPage'
import { AccountPage } from '@/features/account/AccountPage'
import { DataPage } from '@/features/account/DataPage'
import { AcknowledgePage } from '@/features/decision/AcknowledgePage'
import { DecisionsPage } from '@/features/decision/DecisionsPage'
import { ResiliencePage } from '@/features/evidence/ResiliencePage'
import { MembersPage } from '@/features/account/MembersPage'
import { NetworkPage } from '@/features/account/NetworkPage'
import { PracticeSignIn } from '@/features/account/PracticeSignIn'
import { DemoTour } from '@/features/overview/DemoTour'
import { OverviewPage } from '@/features/overview/OverviewPage'
import { WelcomePage } from '@/features/overview/WelcomePage'
import { AppShell } from './AppShell'
import { NotFound } from './NotFound'
import { PublicLayout } from './PublicLayout'
import { OrgShortcut } from './OrgShortcut'
import { RequireSignIn } from './RequireSignIn'
import { WorkspacePage } from './WorkspacePage'

/**
 * Route table. Open to everyone: the welcome page, sign-in and driver links. Everything in the
 * app shell needs an account (practice accounts count), like most SaaS products.
 */
export const routes: RouteObject[] = [
  // a driver's link (/ack#<token>): a page of its own, without the app's menus. The token is
  // in the fragment, which browsers never send to a server (D-78). Old /ack/<token> links
  // reach the same page, which says they are no longer valid.
  { path: 'ack', element: <AcknowledgePage /> },
  { path: 'ack/*', element: <AcknowledgePage /> },
  {
    element: <PublicLayout />,
    children: [
      { index: true, element: <WelcomePage /> },
      { path: 'signin', element: <PracticeSignIn /> },
    ],
  },
  {
    element: <AppShell />,
    children: [
      { path: 'account/try', element: <Navigate to="/signin" replace /> },
      {
        element: <RequireSignIn />,
        children: [
          { path: 'overview', element: <OverviewPage /> },
          { path: 'demo', element: <DemoTour /> },
          { path: 'account', element: <AccountPage /> },
          // menu items: the matching page of the organization the user works in
          { path: 'report', element: <OrgShortcut title="Report incident" to="decisions#report" /> },
          { path: 'decisions', element: <OrgShortcut title="Decisions" to="decisions" /> },
          { path: 'resilience', element: <OrgShortcut title="Resilience" to="resilience" /> },
          { path: 'data', element: <OrgShortcut title="Data" to="data" /> },
          // older menu entries and links: the same Decisions page
          { path: 'impact/:runId?', element: <OrgShortcut title="Impact" to="decisions" /> },
          { path: 'plans/:runId?', element: <OrgShortcut title="Plans" to="decisions" /> },
          { path: 'proof/:runId?', element: <OrgShortcut title="Proof" to="decisions" /> },
          { path: 'fleet', element: <OrgShortcut title="Fleet" to="network?tab=vehicles" /> },
          { path: 'shipments', element: <OrgShortcut title="Shipments" to="network?tab=shipments" /> },
          { path: 'hubs', element: <OrgShortcut title="Hubs" to="network?tab=sites" /> },
          // current screens, kept until the new ones replace them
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
          { path: 'account/orgs/:orgId/resilience', element: <ResiliencePage /> },
        ],
      },
      { path: '*', element: <NotFound /> },
    ],
  },
]

export const router = createBrowserRouter(routes)
