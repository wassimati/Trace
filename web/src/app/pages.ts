/**
 * Page registry, browser build: every page is its own chunk, loaded on first visit (React Router
 * `lazy`). Tests resolve '@/app/pages' to pages.eager.ts instead (vite.config.ts), so rendering a
 * route stays synchronous there; pages.test.ts checks both registries name the same components.
 */
import type { ComponentType } from 'react'
import type { PageName, PageRoute } from './pageNames'

function lazyPage<M>(load: () => Promise<M>, name: keyof M): PageRoute {
  return { lazy: () => load().then((m) => ({ Component: m[name] as ComponentType })) }
}

export const pages: Record<PageName, PageRoute> = {
  GuidedPage: lazyPage(() => import('@/features/guided/GuidedPage'), 'GuidedPage'),
  IncidentIntake: lazyPage(() => import('@/features/incident/IncidentIntake'), 'IncidentIntake'),
  AiPage: lazyPage(() => import('@/features/ai/AiPage'), 'AiPage'),
  AccountPage: lazyPage(() => import('@/features/account/AccountPage'), 'AccountPage'),
  DataPage: lazyPage(() => import('@/features/account/DataPage'), 'DataPage'),
  AcknowledgePage: lazyPage(() => import('@/features/decision/AcknowledgePage'), 'AcknowledgePage'),
  DecisionsPage: lazyPage(() => import('@/features/decision/DecisionsPage'), 'DecisionsPage'),
  ResiliencePage: lazyPage(() => import('@/features/evidence/ResiliencePage'), 'ResiliencePage'),
  MembersPage: lazyPage(() => import('@/features/account/MembersPage'), 'MembersPage'),
  NetworkPage: lazyPage(() => import('@/features/account/NetworkPage'), 'NetworkPage'),
  DemoTour: lazyPage(() => import('@/features/overview/DemoTour'), 'DemoTour'),
  OverviewPage: lazyPage(() => import('@/features/overview/OverviewPage'), 'OverviewPage'),
  WorkspacePage: lazyPage(() => import('@/app/WorkspacePage'), 'WorkspacePage'),
  PracticeSignIn: lazyPage(() => import('@/features/account/PracticeSignIn'), 'PracticeSignIn'),
  WelcomePage: lazyPage(() => import('@/features/overview/WelcomePage'), 'WelcomePage'),
}
