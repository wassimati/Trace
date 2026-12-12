import { createBrowserRouter, Navigate, type RouteObject } from 'react-router'
import { pages } from '@/app/pages'
import { AppShell } from './AppShell'
import { NotFound } from './NotFound'
import { PublicLayout } from './PublicLayout'
import { OrgShortcut } from './OrgShortcut'
import { RequireSignIn } from './RequireSignIn'

/**
 * Route table. Open to everyone: the welcome page, sign-in and driver links. Everything in the
 * app shell needs an account (practice accounts count), like most SaaS products.
 */
export const routes: RouteObject[] = [
  // a driver's link (/ack#<token>): a page of its own, without the app's menus. The token is
  // in the fragment, which browsers never send to a server (D-78). Old /ack/<token> links
  // reach the same page, which says they are no longer valid.
  { path: 'ack', ...pages.AcknowledgePage },
  { path: 'ack/*', ...pages.AcknowledgePage },
  {
    element: <PublicLayout />,
    children: [
      { index: true, ...pages.WelcomePage },
      { path: 'signin', ...pages.PracticeSignIn },
    ],
  },
  {
    element: <AppShell />,
    children: [
      { path: 'account/try', element: <Navigate to="/signin" replace /> },
      {
        element: <RequireSignIn />,
        children: [
          { path: 'overview', ...pages.OverviewPage },
          { path: 'demo', ...pages.DemoTour },
          { path: 'account', ...pages.AccountPage },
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
          { path: 'ai', ...pages.AiPage },
          { path: 'ai/:runId', ...pages.AiPage },
          { path: 'guided', ...pages.GuidedPage },
          { path: 'guided/:runId', ...pages.GuidedPage },
          { path: 'guided/:runId/:step', ...pages.GuidedPage },
          { path: 'incident', ...pages.IncidentIntake },
          { path: 'workspace', ...pages.WorkspacePage },
          { path: 'workspace/:runId', ...pages.WorkspacePage },
          { path: 'account/orgs/:orgId', ...pages.MembersPage },
          { path: 'account/orgs/:orgId/network', ...pages.NetworkPage },
          { path: 'account/orgs/:orgId/data', ...pages.DataPage },
          { path: 'account/orgs/:orgId/decisions', ...pages.DecisionsPage },
          { path: 'account/orgs/:orgId/resilience', ...pages.ResiliencePage },
        ],
      },
      // dev-only component gallery (D-96): never registered in production builds
      ...(import.meta.env.DEV
        ? [{ path: 'dev/gallery', lazy: () => import('./dev/Gallery').then((m) => ({ Component: m.Gallery })) }]
        : []),
      { path: '*', element: <NotFound /> },
    ],
  },
]

export const router = createBrowserRouter(routes)
