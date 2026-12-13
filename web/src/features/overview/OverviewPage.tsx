import { useQuery } from '@tanstack/react-query'
import { CircleAlert, CircleCheck } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { ApiRequestError, getHealth } from '@/api/client'
import { useDemoMode } from '@/api/demoMode'
import { isPractice } from '@/api/practice'
import { useCurrentOrg } from '@/features/account/useCurrentOrg'
import { Page, PageHeader } from '@/ui/page-header'
import { Button } from '@/ui/primitives/button'
import { CardSkeleton } from '@/ui/skeleton'
import { ErrorState, LoadingState } from '@/ui/states'
import { useDocumentTitle } from '@/ui/useDocumentTitle'
import { cn } from '@/ui/utils'
import { CostChart } from './CostChart'
import { FleetList } from './FleetList'
import { IncidentCard } from './IncidentCard'
import { NetworkMap } from './NetworkMap'
import { OrgOverview } from './OrgOverview'
import { OperationsSummary } from './OperationsSummary'
import { PlanCompare } from './PlanCompare'
import { useOverview } from './useOverview'

/**
 * Overview (Aya 1, UI rebuild phase 2), laid out like a calm operations dashboard: the end
 * result first (KPI strip), then cost over the day and the network map, then the fleet, the
 * live incident and the plan comparison. Every figure comes from the T-07 demo run (a real
 * engine run, or the labelled sample run in demo mode); each card has its own loading and
 * error state, so one failing call never blanks the page.
 */
export function OverviewPage() {
  useDocumentTitle('Overview')
  const { me, orgs, org, real, pending } = useCurrentOrg()
  if (!isPractice() && pending) return <LoadingState label="Loading your organization…" />
  if (real && org) {
    return (
      <Page>
        <PageHeader
          title="Operations overview"
          lead={`${org.name} · your delivery network`}
          actions={
            <Button asChild variant="outline" size="sm" className="h-9">
              <Link to={`/account/orgs/${org.org_id}/network`}>Network & fleet</Link>
            </Button>
          }
        />
        <OrgOverview org={org} />
        <SystemStatus />
      </Page>
    )
  }
  const orgError = real ? orgs.error : null
  return (
    <DemoOverview
      notice={
        orgError ? (
          <ErrorState
            title="Could not load your organization"
            message={errorText(orgError)}
            onRetry={() => void orgs.refetch()}
          />
        ) : real && me.isSuccess && orgs.isSuccess && !org ? (
          <p role="note" className="rounded-md border border-border-strong bg-card p-4 text-sm">
            You are not in an organization yet, so this page shows the demo network.{' '}
            <Link to="/account" className="font-medium text-primary hover:underline">
              Create or join one in your account
            </Link>{' '}
            to see your own.
          </p>
        ) : null
      }
    />
  )
}

/** The demo network's day, for practice accounts and users without an organization. */
function DemoOverview({ notice }: { notice: ReactNode }) {
  const { world, index, story, details, detailsPending, detailsError, retryDetails } = useOverview()
  const incident = story.data?.incident

  return (
    <Page>
      <PageHeader
        title="Overview"
        lead={world.data?.synthetic ? 'Demo delivery network · synthetic data, no real company' : 'Your delivery network today'}
        meta={
          world.data?.synthetic ? (
            <span className="rounded-full bg-surface-2 px-2 py-0.5 text-[11px] font-medium text-muted-foreground">Demo world</span>
          ) : undefined
        }
        actions={
          <Button asChild variant="outline" size="sm" className="h-9">
            <Link to="/demo">Product tour</Link>
          </Button>
        }
      />

      {notice}

      {story.isPending ? (
        <CardSkeleton label="Loading today's disruption…" className="h-56" />
      ) : story.isError ? (
        <ErrorState
          title="Could not load today's disruption"
          message={errorText(story.error)}
          code={story.error instanceof ApiRequestError ? story.error.code : undefined}
          onRetry={() => void story.refetch()}
        />
      ) : story.data ? (
        <OperationsSummary story={story.data} index={index} />
      ) : (
        <ErrorState title="No result to show" message="The demo run finished without a recommended plan." onRetry={() => void story.refetch()} />
      )}

      <div className="grid gap-5 xl:grid-cols-12">
        <div className="min-w-0 xl:col-span-5">
          {story.data && Object.keys(details).length > 0 && !detailsPending ? (
            <CostChart details={details} decisionTime={story.data.incident.decision_time} />
          ) : detailsError ? (
            <ErrorState title="Could not load the plans' results" message={errorText(detailsError)} onRetry={retryDetails} />
          ) : story.isError ? null : (
            <CardSkeleton label="Loading the cost chart…" className="h-96" />
          )}
        </div>
        <div className="order-first min-w-0 xl:order-none xl:col-span-7">
          {index && incident ? (
            <NetworkMap index={index} incidentTruck={incident.target_vehicle_id} decisionTime={incident.decision_time} />
          ) : world.isError ? (
            <ErrorState title="Could not load the network" message={errorText(world.error)} onRetry={() => void world.refetch()} />
          ) : story.isError ? null : (
            <CardSkeleton label="Loading the network map…" className="h-96" />
          )}
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-2 xl:grid-cols-3">
        {index && incident ? (
          <FleetList index={index} incidentTruck={incident.target_vehicle_id} />
        ) : world.isError || story.isError ? null : (
          <CardSkeleton label="Loading the fleet…" />
        )}
        {story.data ? <IncidentCard story={story.data} baseline={details.doNothing} index={index} /> : null}
        {story.data ? <PlanCompare story={story.data} /> : null}
      </div>

      <SystemStatus />
    </Page>
  )
}

function errorText(error: unknown): string {
  if (error instanceof ApiRequestError && error.status === 0) return 'The server cannot be reached. Turn on demo mode to see the sample data.'
  return error instanceof Error ? error.message : 'Unknown error'
}

/** One quiet status line from GET /api/health, at the bottom. Icon + words, not colour alone. */
function SystemStatus() {
  const demo = useDemoMode()
  const health = useQuery({ queryKey: ['health', demo], queryFn: getHealth, retry: false, enabled: !demo })
  if (demo) {
    return (
      <section aria-label="System status" className="border-t border-border pt-4">
        <p className="flex items-center gap-x-5 text-[13px] text-muted-foreground">
          <span className="text-xs font-semibold tracking-wider uppercase">System</span>
          Demo mode: no server is used.
        </p>
      </section>
    )
  }
  return (
    <section aria-label="System status" className="border-t border-border pt-4">
      <p className="flex flex-wrap items-center gap-x-5 gap-y-2 text-[13px] text-muted-foreground" aria-live="polite">
        <span className="text-xs font-semibold tracking-wider uppercase">System</span>
        {health.isPending && <span>Checking…</span>}
        {health.isError && <StatusItem ok={false} label="Backend unreachable" />}
        {health.isSuccess && (
          <>
            <StatusItem ok={health.data.engine_ready} label={health.data.engine_ready ? 'Engine ready' : 'Engine not ready'} />
            <StatusItem ok={health.data.agents_ready} label={health.data.agents_ready ? 'Agents ready' : 'Agents not ready'} />
            <StatusItem ok={health.data.llm_enabled} label={health.data.llm_enabled ? 'AI on' : 'AI off'} />
            <span className="font-mono text-xs">v{health.data.version}</span>
          </>
        )}
      </p>
    </section>
  )
}

function StatusItem({ ok, label }: { ok: boolean; label: string }) {
  const Icon = ok ? CircleCheck : CircleAlert
  return (
    <span className="inline-flex items-center gap-1.5">
      <Icon aria-hidden className={cn('size-3.5', ok ? 'text-success' : 'text-warning')} />
      {label}
    </span>
  )
}
