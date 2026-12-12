import { useQueries, useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { ApiRequestError } from '@/api/client'
import type { NetworkEntity, Organization } from '@/api/types'
import { getVulnerabilities, listDecisions, listIncidents, listNetwork, listSnapshots } from '@/api/v2'
import { describeIncident } from '@/features/decision/describeIncident'
import { eur, FAILURE_LABEL, showsNumbers } from '@/features/evidence/resilience'
import { CardSkeleton } from '@/ui/skeleton'
import { OrgNetworkMap } from './OrgNetworkMap'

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

function Card({ title, link, children }: { title: string; link?: { to: string; label: string }; children: ReactNode }) {
  return (
    <section aria-label={title} className="flex min-w-0 flex-col rounded-md border border-border-strong bg-card">
      <div className="flex items-center justify-between gap-3 border-b border-border-strong bg-panel-header px-5 py-3">
        <h2 className="text-base font-semibold">{title}</h2>
        {link && (
          <Link to={link.to} className="text-sm font-medium text-primary hover:underline">
            {link.label}
          </Link>
        )}
      </div>
      <div className="flex-1 px-5 py-4 text-sm">{children}</div>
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

/**
 * The Overview of a real organization: its active snapshot, network, latest incidents and
 * approved decisions, and its weakest points from the latest N-1 scan. Every value is read
 * from the v2 API (nothing is computed or started here); each card loads and fails on its own.
 */
export function OrgOverview({ org }: { org: Organization }) {
  const orgId = org.org_id
  const base = `/account/orgs/${orgId}`
  const snapshots = useQuery({ queryKey: ['v2', 'snapshots', orgId], queryFn: ({ signal }) => listSnapshots(orgId, { signal }), retry: false })
  const network = useQueries({
    queries: ENTITIES.map((e) => ({
      queryKey: ['v2', 'network', orgId, e.entity],
      queryFn: ({ signal }: { signal: AbortSignal }) => listNetwork(orgId, e.entity, { signal }),
      retry: false,
    })),
  })
  const incidents = useQuery({ queryKey: ['v2', 'incidents', orgId], queryFn: ({ signal }) => listIncidents(orgId, { signal }), retry: false })
  const decisions = useQuery({ queryKey: ['v2', 'decisions', orgId], queryFn: ({ signal }) => listDecisions(orgId, { signal }), retry: false })
  const vulns = useQuery({ queryKey: ['v2', 'vulnerabilities', orgId], queryFn: ({ signal }) => getVulnerabilities(orgId, { signal }), retry: false })

  const active = snapshots.data?.find((s) => s.active)
  const networkError = network.find((q) => q.isError)?.error
  const records = (entity: NetworkEntity) => network[ENTITIES.findIndex((e) => e.entity === entity)]?.data
  const [sites, lanes, vehicles] = [records('sites'), records('lanes'), records('vehicles')]

  return (
    <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
      <div className="md:col-span-2 xl:col-span-3">
        <Card title="Your network map" link={{ to: `${base}/network`, label: 'Open network' }}>
          {networkError ? (
            <Failed error={networkError} retry={() => network.forEach((q) => q.isError && void q.refetch())} />
          ) : sites && lanes && vehicles ? (
            <OrgNetworkMap sites={sites} lanes={lanes} vehicles={vehicles} />
          ) : (
            <CardSkeleton label="Loading the network…" className="h-48" />
          )}
          <p className="mt-2 text-xs text-muted-foreground">
            Schematic, not to scale: hubs in the middle, other places around them, trucks at their home site. Drawn from
            your network records (the next snapshot you build uses the same records).
          </p>
        </Card>
      </div>
      <Card title="Active snapshot" link={{ to: `${base}/data`, label: 'Data' }}>
        {snapshots.isPending ? (
          <CardSkeleton label="Loading snapshots…" className="h-16" />
        ) : snapshots.isError ? (
          <Failed error={snapshots.error} retry={() => void snapshots.refetch()} />
        ) : active ? (
          <div className="space-y-1">
            <p>
              <span className="font-medium">{active.snapshot_id}</span> · revision {active.revision}
            </p>
            <p className="text-muted-foreground">Built {new Date(active.created_at).toLocaleString()}</p>
            <p className="font-mono text-xs break-all text-muted-foreground">{active.content_hash.slice(0, 23)}…</p>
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

      <Card title="Network" link={{ to: `${base}/network`, label: 'Open network' }}>
        {networkError ? (
          <Failed error={networkError} retry={() => network.forEach((q) => q.isError && void q.refetch())} />
        ) : (
          <dl className="grid grid-cols-3 gap-x-4 gap-y-3">
            {ENTITIES.map((e, i) => (
              <div key={e.entity}>
                <dt className="text-xs text-muted-foreground">
                  <Link to={`${base}/network?tab=${e.tab}`} className="hover:underline">
                    {e.label}
                  </Link>
                </dt>
                <dd className="text-lg font-semibold tabular-nums">{network[i]?.data ? network[i].data.length : '…'}</dd>
              </div>
            ))}
          </dl>
        )}
      </Card>

      <Card title="Weak spots" link={{ to: `${base}/resilience`, label: 'Resilience' }}>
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
          <ol className="space-y-2">
            {vulns.data.failures.slice(0, 3).map((v) => (
              <li key={`${v.failure}-${v.subject_id}`} className="flex justify-between gap-3">
                <span>
                  {FAILURE_LABEL[v.failure]} <span className="font-medium">{v.subject_id}</span> fails
                </span>
                <span className="text-muted-foreground tabular-nums">
                  {eur(v.cost_after_recovery)} after recovery
                  {v.critical_breaches_after_recovery > 0 && ` · ${v.critical_breaches_after_recovery} critical`}
                </span>
              </li>
            ))}
          </ol>
        )}
      </Card>

      <div className="md:col-span-2 xl:col-span-2">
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
                <li key={i.incident_uuid} className="flex flex-wrap justify-between gap-3 py-2">
                  <span className="font-medium">{describeIncident(i)}</span>
                  <span className="text-muted-foreground">reported {new Date(i.created_at).toLocaleString()}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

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
                <li key={d.decision_id} className="flex flex-wrap justify-between gap-2 py-2">
                  <span>
                    <span className="font-medium">#{d.sequence}</span> {d.plan_id}
                  </span>
                  <span className="text-muted-foreground tabular-nums">
                    {eur(d.objective)} · {d.status.toLowerCase()}
                  </span>
                </li>
              ))}
          </ul>
        )}
      </Card>
    </div>
  )
}
