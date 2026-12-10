import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CircleCheck, RefreshCw, TriangleAlert } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router'
import { ApiRequestError } from '@/api/client'
import { isPractice } from '@/api/practice'
import type { AnalysisScenario, AnalysisView, IncidentView, SnapshotSummary } from '@/api/types'
import {
  analyzeIncident,
  approvePlan,
  getAnalysis,
  getMe,
  listDecisions,
  listIncidents,
  listNetwork,
  listOrgs,
  listSnapshots,
  reportIncident,
} from '@/api/v2'
import { ME_KEY, ORGS_KEY } from '@/features/account/keys'
import { PracticeBanner } from '@/features/account/PracticeBanner'
import { Button } from '@/ui/primitives/button'
import { LoadingState } from '@/ui/states'
import { useDocumentTitle } from '@/ui/useDocumentTitle'

const eur = (minor: number, currency = 'EUR') =>
  new Intl.NumberFormat('en-IE', { style: 'currency', currency }).format(minor / 100)

const toMinutes = (hhmm: string) => {
  const [h, m] = hhmm.split(':').map(Number)
  return (h ?? 0) * 60 + (m ?? 0)
}

/**
 * Decisions (TEN-07, Aya 1): report a breakdown, let the engine find and check the fixes,
 * approve one. Approval always names the snapshot the plan was checked on: if the active
 * snapshot changed, the server refuses (409 STALE_SNAPSHOT) and the only way forward is to
 * check the incident again on the current snapshot. Approval is not execution.
 */
export function DecisionsPage() {
  const { orgId = '' } = useParams()
  useDocumentTitle('Decisions')
  const me = useQuery({ queryKey: ME_KEY, queryFn: ({ signal }) => getMe({ signal }), retry: false })
  const orgs = useQuery({ queryKey: ORGS_KEY, queryFn: ({ signal }) => listOrgs({ signal }), retry: false })
  const snapshots = useQuery({
    queryKey: ['v2', 'snapshots', orgId],
    queryFn: ({ signal }) => listSnapshots(orgId, { signal }),
    retry: false,
    enabled: !isPractice(),
  })
  const org = orgs.data?.find((o) => o.org_id === orgId)
  const perms = me.data?.memberships.find((m) => m.org_id === orgId)?.permissions ?? []
  const active = snapshots.data?.find((s) => s.active)

  return (
    <div className="mx-auto max-w-5xl space-y-6 px-6 py-8">
      <div>
        <Link to="/account" className="text-sm font-medium text-primary hover:underline">
          Back to your team
        </Link>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight">Decisions{org ? ` of ${org.name}` : ''}</h1>
      </div>
      {isPractice() ? (
        <PracticeBanner>
          Finding and approving fixes needs the real engine, so it is not part of practice. Try "Report a breakdown" in
          the menu to see the engine work.
        </PracticeBanner>
      ) : (
        <>
          {snapshots.isPending && <LoadingState label="Loading…" />}
          {snapshots.data && !active && (
            <p className="rounded-md border border-border-strong bg-card p-5">
              No snapshot is switched on yet.{' '}
              <Link to={`/account/orgs/${orgId}/data`} className="font-medium text-primary hover:underline">
                Switch one on in Data
              </Link>
              .
            </p>
          )}
          {active && perms.includes('incident:report') && <ReportForm orgId={orgId} active={active} />}
          {active && <Incidents orgId={orgId} active={active} canApprove={perms.includes('decision:approve')} />}
          {perms.includes('decision:read') && <DecisionLog orgId={orgId} />}
        </>
      )}
    </div>
  )
}

function ReportForm({ orgId, active }: { orgId: string; active: SnapshotSummary }) {
  const queryClient = useQueryClient()
  const trucks = useQuery({
    queryKey: ['v2', 'network', orgId, 'vehicles'],
    queryFn: ({ signal }) => listNetwork(orgId, 'vehicles', { signal }),
    retry: false,
  })
  const [truck, setTruck] = useState('')
  const [at, setAt] = useState('08:20')
  const [repair, setRepair] = useState('90')
  const report = useMutation({
    mutationFn: () =>
      reportIncident(orgId, {
        kind: 'VEHICLE_BREAKDOWN',
        subject_id: truck || trucks.data?.[0]?.id || '',
        snapshot_id: active.snapshot_id,
        at_min: toMinutes(at),
        expected_duration_min: Number(repair),
        reported_at: new Date().toISOString(),
        proposed_by: 'HUMAN',
        missing_fields: [],
      }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['v2', 'incidents', orgId] }),
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    report.mutate()
  }
  return (
    <form onSubmit={submit} className="flex flex-wrap items-end gap-3 rounded-md border border-border-strong bg-card p-5">
      <h2 className="w-full text-lg font-semibold">Report a breakdown</h2>
      <label className="flex flex-col gap-1 text-sm font-medium">
        Truck
        <select
          value={truck || trucks.data?.[0]?.id || ''}
          onChange={(e) => setTruck(e.target.value)}
          className="h-9 rounded-md border border-input bg-background px-3 text-sm font-normal"
        >
          {trucks.data?.map((t) => (
            <option key={t.id} value={t.id}>
              {t.id}
            </option>
          ))}
        </select>
      </label>
      <label className="flex flex-col gap-1 text-sm font-medium">
        Breaks down at
        <input
          type="time"
          value={at}
          onChange={(e) => setAt(e.target.value)}
          className="h-9 rounded-md border border-input bg-background px-3 text-sm font-normal"
        />
      </label>
      <label className="flex flex-col gap-1 text-sm font-medium">
        Repair takes (min)
        <input
          type="number"
          min={1}
          max={1440}
          value={repair}
          onChange={(e) => setRepair(e.target.value)}
          className="h-9 w-28 rounded-md border border-input bg-background px-3 text-sm font-normal"
        />
      </label>
      <Button type="submit" disabled={report.isPending || !trucks.data?.length}>
        Report
      </Button>
      {report.isError && (
        <p role="alert" className="w-full text-sm text-destructive">
          Not reported: {report.error.message}
        </p>
      )}
    </form>
  )
}

function Incidents({ orgId, active, canApprove }: { orgId: string; active: SnapshotSummary; canApprove: boolean }) {
  const incidents = useQuery({
    queryKey: ['v2', 'incidents', orgId],
    queryFn: ({ signal }) => listIncidents(orgId, { signal }),
    retry: false,
  })
  if (incidents.isPending) return <LoadingState label="Loading incidents…" />
  if (incidents.isError) return <p className="text-destructive">Incidents could not be loaded: {incidents.error.message}</p>
  if (incidents.data.length === 0) return <p className="text-muted-foreground">No breakdown reported yet.</p>
  return (
    <section aria-labelledby="inc-h" className="space-y-3">
      <h2 id="inc-h" className="text-lg font-semibold">
        Breakdowns
      </h2>
      {incidents.data.map((incident) => (
        <IncidentCard key={incident.incident_uuid} orgId={orgId} incident={incident} active={active} canApprove={canApprove} />
      ))}
    </section>
  )
}

function describe(incident: IncidentView): string {
  const d = incident.draft as { subject_id?: string; at_min?: number; expected_duration_min?: number }
  const time = d.at_min === undefined ? '' : ` at ${String(Math.floor(d.at_min / 60)).padStart(2, '0')}:${String(d.at_min % 60).padStart(2, '0')}`
  return `Truck ${d.subject_id ?? '?'} breaks down${time}${d.expected_duration_min ? `, repair ${d.expected_duration_min} min` : ''}`
}

function IncidentCard({
  orgId,
  incident,
  active,
  canApprove,
}: {
  orgId: string
  incident: IncidentView
  active: SnapshotSummary
  canApprove: boolean
}) {
  const [analysisId, setAnalysisId] = useState<string | null>(null)
  const start = useMutation({
    mutationFn: () => analyzeIncident(orgId, incident.incident_uuid, active.content_hash),
    onSuccess: (a) => setAnalysisId(a.analysis_id),
  })
  return (
    <article className="rounded-md border border-border-strong bg-card p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="font-medium">{describe(incident)}</p>
        {!analysisId && (
          <Button size="sm" onClick={() => start.mutate()} disabled={start.isPending}>
            Find fixes
          </Button>
        )}
      </div>
      {start.isError && <p className="mt-2 text-sm text-destructive">{start.error.message}</p>}
      {analysisId && (
        <Analysis
          orgId={orgId}
          analysisId={analysisId}
          active={active}
          canApprove={canApprove}
          onRecheck={() => start.mutate()}
          rechecking={start.isPending}
        />
      )}
    </article>
  )
}

function Analysis({
  orgId,
  analysisId,
  active,
  canApprove,
  onRecheck,
  rechecking,
}: {
  orgId: string
  analysisId: string
  active: SnapshotSummary
  canApprove: boolean
  onRecheck: () => void
  rechecking: boolean
}) {
  const queryClient = useQueryClient()
  const analysis = useQuery({
    queryKey: ['v2', 'analysis', orgId, analysisId],
    queryFn: ({ signal }) => getAnalysis(orgId, analysisId, { signal }),
    retry: false,
    refetchInterval: (q) => (['succeeded', 'failed', 'cancelled'].includes(q.state.data?.job.status ?? '') ? false : 1000),
  })
  const [staleFromServer, setStaleFromServer] = useState<string[] | null>(null)
  const approve = useMutation({
    mutationFn: (s: AnalysisScenario) =>
      approvePlan(orgId, {
        analysis_id: analysisId,
        plan_id: s.plan_id,
        base_snapshot_hash: analysis.data!.snapshot_hash,
        expected_objective: { amount_minor: s.metrics.objective.amount_minor, currency: s.metrics.objective.currency ?? 'EUR' },
      }),
    onError: (e) => {
      if (e instanceof ApiRequestError && e.code === 'STALE_SNAPSHOT') {
        const changed = e.details.changed
        setStaleFromServer(Array.isArray(changed) ? changed.map(changeLabel) : [])
        void queryClient.invalidateQueries({ queryKey: ['v2', 'snapshots', orgId] })
      }
    },
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['v2', 'decisions', orgId] }),
  })

  const a: AnalysisView | undefined = analysis.data
  if (!a) return <LoadingState label="Starting the check…" />
  if (a.job.status === 'failed') return <p className="mt-3 text-sm text-destructive">The check failed: {a.job.error_message}</p>
  if (a.job.status !== 'succeeded') return <LoadingState label="TRACE is testing the fixes…" />

  const stale = staleFromServer !== null || a.snapshot_hash !== active.content_hash
  const ranked = [...a.scenarios].sort((x, y) => x.metrics.objective.amount_minor - y.metrics.objective.amount_minor)
  return (
    <div className="mt-4 space-y-3">
      {stale && (
        <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-warning/40 bg-warning-soft px-4 py-3 text-sm text-warning">
          <span className="flex items-center gap-2">
            <TriangleAlert className="size-4 shrink-0" aria-hidden />
            The network changed since this check
            {staleFromServer && staleFromServer.length > 0 ? ` (${staleFromServer.join(', ')})` : ''}.{' '}
            {staleFromServer !== null && a.snapshot_hash === active.content_hash ? (
              <>
                The edits are not in the active snapshot yet: build and activate a new one on the{' '}
                <Link to={`/account/orgs/${orgId}/data`} className="underline">
                  Data page
                </Link>
                , then check again.
              </>
            ) : (
              'Check it again before approving.'
            )}
          </span>
          <Button size="sm" variant="outline" onClick={onRecheck} disabled={rechecking}>
            <RefreshCw aria-hidden /> Check again
          </Button>
        </div>
      )}
      <ul className="divide-y divide-border rounded-md border border-border">
        {ranked.map((s) => (
          <li key={s.scenario_id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-2 text-sm">
            <span>
              <span className="font-medium">{eur(s.metrics.objective.amount_minor, s.metrics.objective.currency ?? 'EUR')}</span>
              {s.plan_id === a.recommended_plan_id && (
                <span className="ml-2 rounded bg-primary/10 px-2 py-0.5 text-xs font-medium text-primary">Recommended</span>
              )}
              <span className="ml-2 text-muted-foreground">
                {s.metrics.on_time} on time · {s.metrics.late} late · {s.metrics.unfulfilled} missed
                {!s.feasible && ' · not workable'}
              </span>
            </span>
            {canApprove && s.feasible && (
              <Button size="sm" disabled={stale || approve.isPending} onClick={() => approve.mutate(s)}>
                Approve
              </Button>
            )}
          </li>
        ))}
      </ul>
      {approve.isSuccess && (
        <p role="status" className="flex items-center gap-2 text-sm text-success">
          <CircleCheck className="size-4" aria-hidden /> Approved. Nothing is sent to drivers automatically.
        </p>
      )}
      {approve.isError && !(approve.error instanceof ApiRequestError && approve.error.code === 'STALE_SNAPSHOT') && (
        <p role="alert" className="text-sm text-destructive">
          Not approved: {approve.error.message}
        </p>
      )}
    </div>
  )
}

function DecisionLog({ orgId }: { orgId: string }) {
  const log = useQuery({ queryKey: ['v2', 'decisions', orgId], queryFn: ({ signal }) => listDecisions(orgId, { signal }), retry: false })
  if (!log.data || log.data.length === 0) return null
  return (
    <section aria-labelledby="log-h" className="rounded-md border border-border-strong bg-card">
      <h2 id="log-h" className="border-b border-border-strong bg-panel-header px-5 py-3 text-lg font-semibold">
        Approved plans
      </h2>
      <ul className="divide-y divide-border">
        {log.data.map((d) => (
          <li key={d.decision_id} className="flex flex-wrap justify-between gap-3 px-5 py-2 text-sm">
            <span className="font-medium">
              #{d.sequence} · {d.plan_id} · {eur(d.objective.amount_minor, d.objective.currency ?? 'EUR')}
            </span>
            <span className="text-muted-foreground">
              {d.status.toLowerCase()} · {new Date(d.approved_at).toLocaleString()}
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** One entry of STALE_SNAPSHOT `details.changed`: the API sends `{entity, id, change}`
 * (ENG-06); `{entity: 'network', id: 'watermark'}` means a record was edited and restored. */
function changeLabel(c: unknown): string {
  if (c && typeof c === 'object' && 'entity' in c && 'id' in c) {
    const { entity, id } = c as { entity: unknown; id: unknown }
    return id === 'watermark' ? 'a record was edited' : `${String(entity)}/${String(id)}`
  }
  return String(c)
}
