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
import { RebuildPlaceholder } from './RebuildPlaceholder'
import { RequireSignIn } from './RequireSignIn'
import { WorkspacePage } from './WorkspacePage'

const GUIDED = { label: 'Open the current incident flow', to: '/guided' }
const WORKSPACE = { label: 'Open the current workspace', to: '/workspace' }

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
          // new incident flow and network pages (UI rebuild; content lands phase by phase)
          { path: 'report', element: <RebuildPlaceholder title="Report incident" today={GUIDED} /> },
          { path: 'impact/:runId?', element: <RebuildPlaceholder title="Impact" today={GUIDED} /> },
          { path: 'plans/:runId?', element: <RebuildPlaceholder title="Plans" today={GUIDED} /> },
          { path: 'proof/:runId?', element: <RebuildPlaceholder title="Proof" today={GUIDED} /> },
          { path: 'fleet', element: <RebuildPlaceholder title="Fleet" today={WORKSPACE} /> },
          { path: 'shipments', element: <RebuildPlaceholder title="Shipments" today={WORKSPACE} /> },
          { path: 'hubs', element: <RebuildPlaceholder title="Hubs" today={WORKSPACE} /> },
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
