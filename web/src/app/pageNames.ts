import type { RouteObject } from 'react-router'

/** The pages of the route table (one chunk each in the browser build). */
export const PAGE_NAMES = [
  'GuidedPage',
  'IncidentIntake',
  'AiPage',
  'AccountPage',
  'DataPage',
  'AcknowledgePage',
  'DecisionsPage',
  'ResiliencePage',
  'MembersPage',
  'NetworkPage',
  'DemoTour',
  'OverviewPage',
  'WorkspacePage',
  'PracticeSignIn',
  'WelcomePage',
] as const

export type PageName = (typeof PAGE_NAMES)[number]

/** What a page contributes to its route: a component now, or a loader for one. */
export type PageRoute = Pick<RouteObject, 'Component' | 'lazy'>
