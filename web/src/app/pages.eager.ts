/** Page registry for tests: the same pages as pages.ts, imported eagerly (no async route loading). */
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
import { DemoTour } from '@/features/overview/DemoTour'
import { OverviewPage } from '@/features/overview/OverviewPage'
import { WorkspacePage } from '@/app/WorkspacePage'
import { PracticeSignIn } from '@/features/account/PracticeSignIn'
import { WelcomePage } from '@/features/overview/WelcomePage'
import type { PageName, PageRoute } from './pageNames'

export const pages: Record<PageName, PageRoute> = {
  GuidedPage: { Component: GuidedPage },
  IncidentIntake: { Component: IncidentIntake },
  AiPage: { Component: AiPage },
  AccountPage: { Component: AccountPage },
  DataPage: { Component: DataPage },
  AcknowledgePage: { Component: AcknowledgePage },
  DecisionsPage: { Component: DecisionsPage },
  ResiliencePage: { Component: ResiliencePage },
  MembersPage: { Component: MembersPage },
  NetworkPage: { Component: NetworkPage },
  DemoTour: { Component: DemoTour },
  OverviewPage: { Component: OverviewPage },
  WorkspacePage: { Component: WorkspacePage },
  PracticeSignIn: { Component: PracticeSignIn },
  WelcomePage: { Component: WelcomePage },
}
