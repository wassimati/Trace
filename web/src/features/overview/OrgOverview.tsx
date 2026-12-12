import { useQueries, useQuery } from '@tanstack/react-query'
import { useMemo, type ReactNode } from 'react'
import { Link } from 'react-router'
import { ApiRequestError } from '@/api/client'
import type { NetworkEntity, Organization } from '@/api/types'
import { getVulnerabilities, listDecisions, listIncidents, listNetwork, listSnapshots } from '@/api/v2'
import { describeIncident } from '@/features/decision/describeIncident'
import { eur, FAILURE_LABEL, showsNumbers } from '@/features/evidence/resilience'
import { CardSkeleton, Skeleton } from '@/ui/skeleton'
import { MetricStrip, type Metric } from '@/ui/metric-strip'
import { OperationalMap } from '@/widgets/operational-map'
import { qk } from '@/api/queryKeys'

const ENTITIES: { entity: NetworkEntity; label: string; tab: string }[] = [
  { entity: 'sites', label: 'Depots', tab: 'sites' },
  { entity: 'vehicles', label: 'Trucks', tab: 'vehicles' },
  { entity: 'drivers', label: 'Drivers', tab: 'drivers' },
  { entity: 'lanes', label: 'Roads', tab: 'lanes' },
  { entity: 'legs', label: 'Trips', tab: 'legs' },
  { entity: 'shipments', label: 'Shipments', tab: 'shipments' },
]

function why(error: unknown): string {
  if (error instanceof ApiRequestError) {
    if (error.status === 403) return 'Your role cannot see this.'
    if (error.status === 0) return 'The server cannot be reached.'
  }
  return error instanceof Error ? error.message : 'Unknown error'
}

function Card({
  title,
  link,
  children,
  className,
}: {
  title: string
  link?: { to: string; label: string }
  children: ReactNode
  className?: string
}) {
  return (
    <section aria-label={title} className={`flex min-w-0 flex-col rounded-card border border-border bg-card shadow-card ${className ?? ''}`}>
      <div className="flex items-center justify-between gap-3 px-5 pt-4">
        <h2 className="text-[15px] font-semibold">{title}</h2>
        {link && (
          <Link to={link.to} className="text-[13px] font-medium text-primary hover:underline">
            {link.label}
          </Link>
        )}
      </div>
      <div className="flex-1 px-5 pt-3 pb-4 text-[13px]">{children}</div>
    </section>
  )
}

function Failed({ error, retry }: { error: unknown; retry: () => void }) {
  return (
    <p role="alert" className="text-destructive">
      Could not load: {why(error)}{' '}
      <button type="button" className="underline" onClick={retry}>
        Try again
      </button>
    </p>
  )
}

/** A count, or a dash with the reason while it loads or cannot be read. Never a guess. */
function count(q: { data?: unknown[]; isError: boolean } | undefined): ReactNode {
  if (!q) return '—'
  if (q.isError) return <span title="Could not be loaded">—</span>
  if (!q.data) return <Skeleton className="h-7 w-10" />
  return q.data.length
}

/**
 * Operations overview of a real organization (Horizon layout): a strip of record counts, the
 * analytics column (network, snapshot, weak spots), the operational map, then the latest
 * incidents and approved decisions. Every value is read from the v2 API; nothing is computed
 * into a new metric, no trend is shown (the API has no history to compare with), each card
 * loads and fails on its own.
 */
export function OrgOverview({ org }: { org: Organization }) {
  const orgId = org.org_id
  const base = `/account/orgs/${orgId}`
  const snapshots = useQuery({ queryKey: qk.v2.snapshots(orgId), queryFn: ({ signal }) => listSnapshots(orgId, { signal }), retry: false })
  const network = useQueries({
    queries: ENTITIES.map((e) => ({
      queryKey: qk.v2.networkEntity(orgId, e.entity),
      queryFn: ({ signal }: { signal: AbortSignal }) => listNetwork(orgId, e.entity, { signal }),
      retry: false,
    })),
  })
  const incidents = useQuery({ queryKey: qk.v2.incidents(orgId), queryFn: ({ signal }) => listIncidents(orgId, { signal }), retry: false })
  const decisions = useQuery({ queryKey: qk.v2.decisions(orgId), queryFn: ({ signal }) => listDecisions(orgId, { signal }), retry: false })
  const vulns = useQuery({ queryKey: qk.v2.vulnerabilities(orgId), queryFn: ({ signal }) => getVulnerabilities(orgId, { signal }), retry: false })

  const active = snapshots.data?.find((s) => s.active)
  const networkError = network.find((q) => q.isError)?.error
  const q = (entity: NetworkEntity) => network[ENTITIES.findIndex((e) => e.entity === entity)]
  const [sites, lanes, vehicles, legs] = [q('sites')?.data, q('lanes')?.data, q('vehicles')?.data, q('legs')?.data]

  const incidentVehicles = useMemo(
    () =>
      new Set(
        (incidents.data ?? [])
          .map((i) => i.draft as { kind?: string; subject_id?: string })
          .filter((d) => d.kind === 'VEHICLE_BREAKDOWN' && d.subject_id)
          .map((d) => d.subject_id as string),
      ),
    [incidents.data],
  )
  const mapInput = useMemo(
    () => (sites && lanes && vehicles && legs ? { sites, lanes, vehicles, legs, incidentVehicles } : null),
    [sites, lanes, vehicles, legs, incidentVehicles],
  )

  const engineScan = vulns.isSuccess && showsNumbers(vulns.data)
  const metrics: Metric[] = [
    { label: 'Trucks', value: count(q('vehicles')), note: 'in your network records', accent: 'primary' },
    { label: 'Shipments', value: count(q('shipments')), note: 'planned for the snapshot day', accent: 'teal' },
    { label: 'Incidents reported', value: count(incidents), note: 'all time, this organization', accent: 'danger' },
    { label: 'Plans approved', value: count(decisions), note: 'decision records', accent: 'info' },
    {
      label: 'Weak spots',
      value: vulns.isPending ? <Skeleton className="h-7 w-10" /> : engineScan ? vulns.data.failures.length : '—',
      note: engineScan ? 'single failures with a cost (latest scan)' : 'no engine scan yet',
      accent: 'warning',
    },
  ]

  const failures = engineScan ? vulns.data.failures.slice(0, 3) : []
  const worst = Math.max(1, ...failures.map((v) => v.cost_after_recovery.amount_minor))

  return (
    <div className="space-y-5">
      <MetricStrip label="Key figures" metrics={metrics} />

      <div className="grid gap-5 xl:grid-cols-12">
        <div className="grid content-start gap-5 md:grid-cols-2 xl:col-span-5 xl:grid-cols-1">
          <Card title="Network" link={{ to: `${base}/network`, label: 'Open network' }}>
            {networkError ? (
              <Failed error={networkError} retry={() => network.forEach((x) => x.isError && void x.refetch())} />
            ) : (
              <dl className="grid grid-cols-3 gap-2">
                {ENTITIES.map((e, i) => (
                  <div key={e.entity} className="rounded-lg bg-surface-2 px-3 py-2">
                    <dt className="text-[12px] text-muted-foreground">
                      <Link to={`${base}/network?tab=${e.tab}`} className="hover:text-foreground hover:underline">
                        {e.label}
                      </Link>
                    </dt>
                    <dd className="figure text-lg font-semibold">{network[i]?.data ? network[i].data.length : '…'}</dd>
                  </div>
                ))}
              </dl>
            )}
          </Card>

          <Card title="Active snapshot" link={{ to: `${base}/data`, label: 'Data' }}>
            {snapshots.isPending ? (
              <CardSkeleton label="Loading snapshots…" className="h-16" />
            ) : snapshots.isError ? (
              <Failed error={snapshots.error} retry={() => void snapshots.refetch()} />
            ) : active ? (
              <div className="flex items-start gap-3">
                <span aria-hidden className="mt-1 size-2 shrink-0 rounded-full bg-success-fill" />
                <div className="min-w-0 space-y-0.5">
                  <p>
                    <span className="font-medium">{active.snapshot_id}</span> · revision {active.revision}
                  </p>
                  <p className="text-muted-foreground">Built {new Date(active.created_at).toLocaleString()}</p>
                  <p className="font-mono text-[11px] break-all text-muted-foreground">{active.content_hash.slice(0, 23)}…</p>
                </div>
              </div>
            ) : (
              <p className="text-muted-foreground">
                No snapshot is switched on yet, so incidents cannot be checked.{' '}
                <Link to={`${base}/data`} className="font-medium text-primary hover:underline">
                  Build and switch one on
                </Link>
                .
              </p>
            )}
          </Card>

          <Card title="Weak spots" link={{ to: `${base}/resilience`, label: 'Resilience' }} className="md:col-span-2 xl:col-span-1">
            {vulns.isPending ? (
              <CardSkeleton label="Loading the latest scan…" className="h-16" />
            ) : vulns.isError ? (
              vulns.error instanceof ApiRequestError && vulns.error.status === 404 ? (
                <p className="text-muted-foreground">
                  No weak-spot scan on the active snapshot yet.{' '}
                  <Link to={`${base}/resilience`} className="font-medium text-primary hover:underline">
                    Run one in Resilience
                  </Link>
                  .
                </p>
              ) : (
                <Failed error={vulns.error} retry={() => void vulns.refetch()} />
              )
            ) : !showsNumbers(vulns.data) ? (
              <p className="text-muted-foreground">The latest scan did not come from the engine, so its figures are not shown.</p>
            ) : vulns.data.failures.length === 0 ? (
              <p className="text-muted-foreground">The scan found no single failure that costs anything.</p>
            ) : (
              <>
                <p className="mb-2 text-[12px] text-muted-foreground">Cost of the day after recovery, if this one thing fails (engine scan)</p>
                <ol className="space-y-2.5">
                  {failures.map((v) => (
                    <li key={`${v.failure}-${v.subject_id}`}>
                      <div className="flex justify-between gap-3">
                        <span>
                          {FAILURE_LABEL[v.failure]} <span className="font-medium">{v.subject_id}</span> fails
                        </span>
                        <span className="figure text-muted-foreground">
                          {eur(v.cost_after_recovery)} after recovery
                          {v.critical_breaches_after_recovery > 0 && ` · ${v.critical_breaches_after_recovery} critical`}
                        </span>
                      </div>
                      <div aria-hidden className="mt-1 h-1.5 overflow-hidden rounded-full bg-surface-2">
                        <div
                          className={v.critical_breaches_after_recovery > 0 ? 'h-full rounded-full bg-danger-fill' : 'h-full rounded-full bg-amber'}
                          style={{ width: `${Math.max(4, (100 * v.cost_after_recovery.amount_minor) / worst)}%` }}
                        />
                      </div>
                    </li>
                  ))}
                </ol>
              </>
            )}
          </Card>
        </div>

        <div className="order-first min-w-0 xl:order-none xl:col-span-7">
          {networkError ? (
            <Card title="Network map">
              <Failed error={networkError} retry={() => network.forEach((x) => x.isError && void x.refetch())} />
            </Card>
          ) : mapInput ? (
            <OperationalMap input={mapInput} title="Network map" origin="Your network records" height="h-[420px] xl:h-[560px]" />
          ) : (
            <CardSkeleton label="Loading the network…" className="h-[420px] xl:h-[620px]" />
          )}
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Latest incidents" link={{ to: `${base}/decisions`, label: 'Open decisions' }}>
          {incidents.isPending ? (
            <CardSkeleton label="Loading incidents…" className="h-24" />
          ) : incidents.isError ? (
            <Failed error={incidents.error} retry={() => void incidents.refetch()} />
          ) : incidents.data.length === 0 ? (
            <p className="text-muted-foreground">
              No incident reported.{' '}
              <Link to={`${base}/decisions#report`} className="font-medium text-primary hover:underline">
                Report one
              </Link>
              .
            </p>
          ) : (
            <ul className="divide-y divide-border">
              {incidents.data.slice(0, 5).map((i) => (
                <li key={i.incident_uuid} className="flex flex-wrap items-center justify-between gap-3 py-2.5">
                  <span className="flex items-center gap-2 font-medium">
                    <span aria-hidden className="size-2 rounded-full bg-danger-fill" />
                    {describeIncident(i)}
                  </span>
                  <span className="text-muted-foreground">reported {new Date(i.created_at).toLocaleString()}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card title="Latest approved decisions" link={{ to: `${base}/decisions`, label: 'All decisions' }}>
          {decisions.isPending ? (
            <CardSkeleton label="Loading decisions…" className="h-24" />
          ) : decisions.isError ? (
            <Failed error={decisions.error} retry={() => void decisions.refetch()} />
          ) : decisions.data.length === 0 ? (
            <p className="text-muted-foreground">No plan approved yet.</p>
          ) : (
            <ul className="divide-y divide-border">
              {[...decisions.data]
                .sort((a, b) => b.sequence - a.sequence)
                .slice(0, 5)
                .map((d) => (
                  <li key={d.decision_id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                    <span>
                      <span className="font-medium">#{d.sequence}</span> {d.plan_id}
                    </span>
                    <span className="figure text-muted-foreground">
                      {eur(d.objective)} · {d.status.toLowerCase()}
                    </span>
                  </li>
                ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  )
}
