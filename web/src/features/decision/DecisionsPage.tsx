import { AiAnalysisNote, PlanSourceTag } from './AiAnalysisNote'
import { AiSourceNote } from './AiSourceNote'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CircleAlert, CircleCheck, RefreshCw, TriangleAlert } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { Link, useLocation, useParams } from 'react-router'
import { ApiRequestError } from '@/api/client'
import { isPractice } from '@/api/practice'
import type { AnalysisScenario, AnalysisView, IncidentDraft, IncidentView, SnapshotSummary } from '@/api/types'
import {
  analysisAi,
  analyzeIncident,
  approvePlan,
  type AnalysisMode,
  getAnalysis,
  getMe,
  intakeIncident,
  listDecisions,
  listIncidents,
  listNetwork,
  listOrgs,
  listSnapshots,
  reportIncident,
  startLive,
} from '@/api/v2'
import { ME_KEY, ORGS_KEY } from '@/features/account/keys'
import { PracticeBanner } from '@/features/account/PracticeBanner'
import { Page, PageHeader } from '@/ui/page-header'
import { Button } from '@/ui/primitives/button'
import { cn } from '@/ui/utils'
import { ErrorState, LoadingState } from '@/ui/states'
import { useDocumentTitle } from '@/ui/useDocumentTitle'
import { DecisionAi } from './DecisionAi'
import { AckLinks } from './AckLinks'
import { JobProgress } from './JobProgress'
import { SafetyEnvelopePanel } from '@/features/evidence/SafetyEnvelopePanel'
import { aiErrorText, describeDraft, describeIncident } from './describeIncident'
import { qk } from '@/api/queryKeys'

const eur = (minor: number, currency = 'EUR') =>
  new Intl.NumberFormat('en-IE', { style: 'currency', currency }).format(minor / 100)

type IncidentKind = IncidentDraft['kind']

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
    queryKey: qk.v2.snapshots(orgId),
    queryFn: ({ signal }) => listSnapshots(orgId, { signal }),
    retry: false,
    enabled: !isPractice(),
  })
  const org = orgs.data?.find((o) => o.org_id === orgId)
  const perms = me.data?.memberships.find((m) => m.org_id === orgId)?.permissions ?? []
  const active = snapshots.data?.find((s) => s.active)

  return (
    <Page>
      <PageHeader
        back={{ to: '/account', label: 'Back to your team' }}
        title="Decisions"
        lead={`${org ? `${org.name} · ` : ''}report an incident, compare the fixes the engine checked, approve one.`}
        meta={
          active && (
            <span className="rounded-full border border-border bg-card px-2 py-0.5 text-[11px] font-medium text-muted-foreground">
              Snapshot {active.snapshot_id} · revision {active.revision}
            </span>
          )
        }
      />
      {isPractice() ? (
        <PracticeBanner>
          Finding and approving fixes needs the real engine, so it is not part of practice. Try "Report a breakdown" in
          the menu to see the engine work.
        </PracticeBanner>
      ) : (
        <>
          {snapshots.isPending && <LoadingState label="Loading…" />}
          {snapshots.isError && (
            <ErrorState
              title="Could not load the snapshots"
              message={aiErrorText(snapshots.error)}
              onRetry={() => void snapshots.refetch()}
            />
          )}
          {snapshots.data && !active && (
            <p className="rounded-card border border-border bg-card p-5 shadow-card">
              No snapshot is switched on yet.{' '}
              <Link to={`/account/orgs/${orgId}/data`} className="font-medium text-primary hover:underline">
                Switch one on in Data
              </Link>
              .
            </p>
          )}
          <div className="grid items-start gap-5 xl:grid-cols-12">
            {active && perms.includes('incident:report') && (
              <aside className="order-last xl:sticky xl:top-5 xl:col-span-4">
                <ReportForm orgId={orgId} active={active} />
              </aside>
            )}
            <div
              className={cn(
                'min-w-0 space-y-5',
                active && perms.includes('incident:report') ? 'xl:col-span-8' : 'xl:col-span-12',
              )}
            >
              {active && (
                <Incidents
                  orgId={orgId}
                  active={active}
                  canApprove={perms.includes('decision:approve')}
                  canRun={perms.includes('analysis:run')}
                />
              )}
              {perms.includes('decision:read') && <DecisionLog orgId={orgId} canManage={perms.includes('decision:approve')} />}
            </div>
          </div>
        </>
      )}
    </Page>
  )
}

const KINDS: {
  kind: IncidentKind
  label: string
  subject: string
  entity: 'vehicles' | 'drivers' | 'sites' | 'legs'
  minutes: string
}[] = [
  { kind: 'VEHICLE_BREAKDOWN', label: 'A truck breaks down', subject: 'Truck', entity: 'vehicles', minutes: 'Repair takes (min)' },
  { kind: 'DRIVER_UNAVAILABLE', label: 'A driver is unavailable', subject: 'Driver', entity: 'drivers', minutes: 'For (min)' },
  { kind: 'SITE_DISRUPTION', label: 'A site is closed', subject: 'Site', entity: 'sites', minutes: 'For (min)' },
  { kind: 'LEG_DELAY', label: 'A trip is delayed', subject: 'Trip', entity: 'legs', minutes: 'Delay (min)' },
]

const toHhmm = (min: number) => `${String(Math.floor(min / 60) % 24).padStart(2, '0')}:${String(min % 60).padStart(2, '0')}`

/**
 * Report an incident. "Describe it in words" (AI-12) reads a free-text report on the server and
 * only fills in this form: the operator checks it and presses Report. Nothing is reported
 * automatically, and a question comes back when the text is not clear enough.
 */
function ReportForm({ orgId, active }: { orgId: string; active: SnapshotSummary }) {
  const queryClient = useQueryClient()
  // "Report incident" in the menu opens this page at #report
  const { hash } = useLocation()
  useEffect(() => {
    if (hash === '#report') document.getElementById('report')?.scrollIntoView?.({ block: 'start' })
  }, [hash])
  const [kind, setKind] = useState<IncidentKind>('VEHICLE_BREAKDOWN')
  const spec = KINDS.find((k) => k.kind === kind) ?? KINDS[0]!
  const subjects = useQuery({
    queryKey: qk.v2.networkEntity(orgId, spec.entity),
    queryFn: ({ signal }) => listNetwork(orgId, spec.entity, { signal }),
    retry: false,
  })
  const [subject, setSubject] = useState('')
  const [at, setAt] = useState('08:20')
  const [repair, setRepair] = useState('90')
  const [sourceText, setSourceText] = useState<string | null>(null)
  const chosen = subject || subjects.data?.[0]?.id || ''
  const report = useMutation({
    mutationFn: () =>
      reportIncident(orgId, {
        kind,
        subject_id: chosen,
        snapshot_id: active.snapshot_id,
        at_min: toMinutes(at),
        expected_duration_min: Number(repair),
        reported_at: new Date().toISOString(),
        proposed_by: 'HUMAN',
        missing_fields: [],
        ...(sourceText ? { source_text: sourceText } : {}),
      }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: qk.v2.incidents(orgId) }),
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    report.mutate()
  }
  const fill = (d: IncidentDraft, text: string) => {
    setKind(d.kind)
    setSubject(d.subject_id)
    setAt(toHhmm(d.at_min))
    if (d.expected_duration_min) setRepair(String(d.expected_duration_min))
    setSourceText(text)
  }
  const input = 'h-9 w-full rounded-lg border border-input bg-card px-3 text-[13px] font-normal'
  const field = 'flex min-w-0 flex-col gap-1 text-[13px] font-medium'
  return (
    <div id="report" className="scroll-mt-20 space-y-4 rounded-card border border-border bg-card p-5 shadow-card">
      <div>
        <h2 className="text-[15px] font-semibold">Report an incident</h2>
        <p className="mt-0.5 text-[12px] text-muted-foreground">Recorded against snapshot {active.snapshot_id}. The engine checks fixes after.</p>
      </div>
      <DescribeInWords orgId={orgId} active={active} onDraft={fill} />
      <form onSubmit={submit} aria-label="Incident details" className="grid grid-cols-2 items-end gap-3 border-t border-border pt-4 sm:grid-cols-4 xl:grid-cols-2">
        <label className={cn(field, 'col-span-2 sm:col-span-1 xl:col-span-2')}>
          What happened
          <select
            value={kind}
            onChange={(e) => {
              setKind(e.target.value as IncidentKind)
              setSubject('')
            }}
            className={input}
          >
            {KINDS.map((k) => (
              <option key={k.kind} value={k.kind}>
                {k.label}
              </option>
            ))}
          </select>
        </label>
        <label className={cn(field, 'col-span-2 sm:col-span-1 xl:col-span-2')}>
          {spec.subject}
          <select value={chosen} onChange={(e) => setSubject(e.target.value)} className={input}>
            {subject && !subjects.data?.some((s) => s.id === subject) && <option value={subject}>{subject}</option>}
            {subjects.data?.map((t) => (
              <option key={t.id} value={t.id}>
                {t.id}
              </option>
            ))}
          </select>
        </label>
        <label className={field}>
          Starts at
          <input type="time" value={at} onChange={(e) => setAt(e.target.value)} className={input} />
        </label>
        <label className={field}>
          {spec.minutes}
          <input
            type="number"
            min={1}
            max={1440}
            value={repair}
            onChange={(e) => setRepair(e.target.value)}
            className={input}
          />
        </label>
        <Button type="submit" className="col-span-2 sm:col-span-4 xl:col-span-2" disabled={report.isPending || !chosen}>
          Report
        </Button>
        {report.isSuccess && (
          <p role="status" className="col-span-full flex items-center gap-1.5 text-[13px] text-success">
            <CircleCheck aria-hidden className="size-4" /> Reported. It is listed under Incidents.
          </p>
        )}
        {subjects.isError && (
          <p role="alert" className="col-span-full text-[13px] text-destructive">
            The {spec.entity} could not be loaded: {subjects.error.message}
          </p>
        )}
        {subjects.data?.length === 0 && (
          <p className="col-span-full text-[13px] text-muted-foreground">
            No {spec.entity} in the network yet.{' '}
            <Link to={`/account/orgs/${orgId}/network`} className="font-medium text-primary hover:underline">
              Add them in Network
            </Link>
            .
          </p>
        )}
        {report.isError && (
          <p role="alert" className="col-span-full text-[13px] text-destructive">
            Not reported: {report.error.message}
          </p>
        )}
      </form>
    </div>
  )
}

function DescribeInWords({
  orgId,
  active,
  onDraft,
}: {
  orgId: string
  active: SnapshotSummary
  onDraft: (d: IncidentDraft, text: string) => void
}) {
  const [text, setText] = useState('')
  const read = useMutation({
    mutationFn: (t: string) => intakeIncident(orgId, t, active.snapshot_id),
    onSuccess: (r, t) => {
      if (r.kind === 'draft') onDraft(r.draft, t)
    },
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (text.trim()) read.mutate(text.trim())
  }
  const result = read.data
  return (
    <form onSubmit={submit} className="space-y-2">
      <label className="flex flex-col gap-1 text-[13px] font-medium">
        Describe it in words
        <textarea
          value={text}
          maxLength={2000}
          rows={2}
          onChange={(e) => setText(e.target.value)}
          placeholder="Truck T-07 broke down at 08:20, repair about 90 minutes"
          className="rounded-lg border border-input bg-card px-3 py-2 text-[13px] font-normal"
        />
      </label>
      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" size="sm" variant="outline" disabled={read.isPending || !text.trim()}>
          Fill in the form
        </Button>
        <span className="text-xs text-muted-foreground">Nothing is reported until you check the form and press Report.</span>
      </div>
      {read.isError && (
        <p role="alert" className="text-sm text-destructive">
          {aiErrorText(read.error)}
        </p>
      )}
      {result?.kind === 'draft' && (
        <p role="status" className="text-sm text-success">
          Filled in: {describeDraft(result.draft)}. Check it below.
          <AiSourceNote source={result.source} />
        </p>
      )}
      {result?.kind === 'clarify' && (
        <div role="status" className="rounded-lg border border-warning/30 bg-warning-soft px-3 py-2 text-[13px] text-warning">
          <p>{result.request.question}</p>
          {result.request.candidate_ids.length > 0 && <p className="mt-1">Did you mean: {result.request.candidate_ids.join(', ')}?</p>}
          <AiSourceNote source={result.source} />
        </div>
      )}
    </form>
  )
}

function Incidents({
  orgId,
  active,
  canApprove,
  canRun,
}: {
  orgId: string
  active: SnapshotSummary
  canApprove: boolean
  canRun: boolean
}) {
  const incidents = useQuery({
    queryKey: qk.v2.incidents(orgId),
    queryFn: ({ signal }) => listIncidents(orgId, { signal }),
    retry: false,
  })
  if (incidents.isPending) return <LoadingState label="Loading incidents…" />
  if (incidents.isError)
    return (
      <ErrorState
        title="Incidents could not be loaded"
        message={aiErrorText(incidents.error)}
        onRetry={() => void incidents.refetch()}
      />
    )
  if (incidents.data.length === 0)
    return (
      <p className="rounded-card border border-dashed border-border-strong bg-card p-6 text-center text-muted-foreground">
        No breakdown reported yet.
      </p>
    )
  return (
    <section aria-labelledby="inc-h" className="space-y-3">
      <h2 id="inc-h" className="flex items-center gap-2 text-[15px] font-semibold">
        Breakdowns
        <span className="figure rounded-full bg-surface-2 px-2 py-0.5 text-[12px] font-medium text-muted-foreground">{incidents.data.length}</span>
      </h2>
      {incidents.data.map((incident) => (
        <IncidentCard
          key={incident.incident_uuid}
          orgId={orgId}
          incident={incident}
          active={active}
          canApprove={canApprove}
          canRun={canRun}
        />
      ))}
    </section>
  )
}

function IncidentCard({
  orgId,
  incident,
  active,
  canApprove,
  canRun,
}: {
  orgId: string
  incident: IncidentView
  active: SnapshotSummary
  canApprove: boolean
  canRun: boolean
}) {
  const [analysisId, setAnalysisId] = useState<string | null>(null)
  const [mode, setMode] = useState<AnalysisMode>('deterministic')
  const start = useMutation({
    // a failed or cancelled earlier check is skipped: the button always gives a live or finished one
    mutationFn: ({ m }: { m: AnalysisMode; retry: boolean }) =>
      startLive((n) => analyzeIncident(orgId, incident.incident_uuid, active.content_hash, m, n)),
    onSuccess: (a, { m }) => {
      setMode(m)
      setAnalysisId(a.analysis_id)
    },
  })
  return (
    <article className="rounded-card border border-border bg-card p-4 shadow-card sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-3">
          <span aria-hidden className="flex size-9 shrink-0 items-center justify-center rounded-full bg-danger-soft text-danger">
            <CircleAlert className="size-[18px]" />
          </span>
          <div className="min-w-0">
            <p className="font-medium">{describeIncident(incident)}</p>
            <p className="text-[12px] text-muted-foreground">Reported {new Date(incident.created_at).toLocaleString()}</p>
          </div>
        </div>
        {!analysisId && (
          <span className="flex flex-wrap gap-2">
            <Button size="sm" onClick={() => start.mutate({ m: 'deterministic', retry: false })} disabled={start.isPending}>
              Find fixes
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => start.mutate({ m: 'ai_assisted', retry: false })}
              disabled={start.isPending}
              title="TRACE's own search plus plans proposed by the AI model. Every plan is checked by the engine."
            >
              Find fixes with AI
            </Button>
          </span>
        )}
      </div>
      {start.isError && (
        <p role="alert" className="mt-2 text-sm text-destructive">
          The check could not start: {aiErrorText(start.error)}
        </p>
      )}
      {analysisId && (
        <Analysis
          orgId={orgId}
          analysisId={analysisId}
          incidentUuid={incident.incident_uuid}
          active={active}
          canApprove={canApprove}
          canRun={canRun}
          onRecheck={(retry) => start.mutate({ m: mode, retry })}
          rechecking={start.isPending}
        />
      )}
    </article>
  )
}

function Analysis({
  orgId,
  analysisId,
  incidentUuid,
  active,
  canApprove,
  canRun,
  onRecheck,
  rechecking,
}: {
  orgId: string
  analysisId: string
  incidentUuid: string
  active: SnapshotSummary
  canApprove: boolean
  canRun: boolean
  /** retry: the last check failed or was cancelled, so ask for a new one */
  onRecheck: (retry: boolean) => void
  rechecking: boolean
}) {
  const queryClient = useQueryClient()
  const analysis = useQuery({
    queryKey: qk.v2.analysis(orgId, analysisId),
    queryFn: ({ signal }) => getAnalysis(orgId, analysisId, { signal }),
    retry: false,
    refetchInterval: (q) =>
      q.state.status === 'error' || ['succeeded', 'failed', 'cancelled'].includes(q.state.data?.job.status ?? '') ? false : 1000,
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
        void queryClient.invalidateQueries({ queryKey: qk.v2.snapshots(orgId) })
      }
    },
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: qk.v2.decisions(orgId) }),
  })

  const a: AnalysisView | undefined = analysis.data
  if (analysis.isError)
    return (
      <p role="alert" className="mt-3 text-sm text-destructive">
        The check could not be loaded: {analysis.error.message}{' '}
        <button type="button" className="underline" onClick={() => void analysis.refetch()}>
          Try again
        </button>
      </p>
    )
  if (!a) return <LoadingState label="Starting the check…" />
  if (a.job.status === 'failed' || a.job.status === 'cancelled')
    return (
      <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
        <p className={a.job.status === 'failed' ? 'text-destructive' : 'text-muted-foreground'}>
          {a.job.status === 'failed' ? `The check failed: ${a.job.error_message ?? a.job.error_code ?? ''}` : 'The check was cancelled.'}
        </p>
        {canRun && (
          <Button size="sm" variant="outline" onClick={() => onRecheck(true)} disabled={rechecking}>
            <RefreshCw aria-hidden /> Check again
          </Button>
        )}
      </div>
    )
  if (a.job.status !== 'succeeded')
    return (
      <JobProgress
        orgId={orgId}
        job={a.job}
        label="TRACE is testing the fixes…"
        canCancel={canRun}
        onCancelled={() => void analysis.refetch()}
      />
    )

  const ai = analysisAi(a)
  const stale = staleFromServer !== null || a.snapshot_hash !== active.content_hash
  const ranked = [...a.scenarios].sort((x, y) => x.metrics.objective.amount_minor - y.metrics.objective.amount_minor)
  const recommendedCost = ranked.find((s) => s.plan_id === a.recommended_plan_id)?.metrics.objective.amount_minor ?? null
  const worstCost = Math.max(1, ...ranked.map((s) => s.metrics.objective.amount_minor))
  return (
    <div className="mt-4 space-y-3">
      {stale && (
        <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-warning/30 bg-warning-soft px-4 py-3 text-[13px] text-warning">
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
          <Button size="sm" variant="outline" onClick={() => onRecheck(false)} disabled={rechecking}>
            <RefreshCw aria-hidden /> Check again
          </Button>
        </div>
      )}
      {ai && <AiAnalysisNote ai={ai} />}
      <div className="flex flex-wrap items-baseline justify-between gap-2 pt-1">
        <h3 className="text-[13px] font-semibold">Plans checked by the engine</h3>
        <p className="text-[12px] text-muted-foreground">Cost of the day for each plan, cheapest first</p>
      </div>
      <ul aria-label="Plans checked by the engine" className="space-y-2">
        {ranked.map((s) => {
          const recommended = s.plan_id === a.recommended_plan_id
          const cost = s.metrics.objective.amount_minor
          const more = recommendedCost !== null && s.feasible && !recommended ? cost - recommendedCost : 0
          return (
            <li
              key={s.scenario_id}
              className={cn(
                'rounded-lg border p-3 text-[13px] sm:px-4',
                recommended ? 'border-primary-border bg-primary-soft/50' : 'border-border bg-card',
              )}
            >
              <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                <span className="figure text-[17px] font-semibold">{eur(cost, s.metrics.objective.currency ?? 'EUR')}</span>
                {recommended && (
                  <span className="rounded-full bg-primary px-2 py-0.5 text-[11px] font-semibold text-primary-foreground">Recommended</span>
                )}
                <PlanSourceTag source={s.source ?? null} feasible={s.feasible} />
                {more > 0 && (
                  <span className="figure text-[12px] text-muted-foreground">
                    +{eur(more, s.metrics.objective.currency ?? 'EUR')} vs recommended
                  </span>
                )}
                {canApprove && s.feasible && (
                  <Button
                    size="sm"
                    variant={recommended ? 'default' : 'outline'}
                    className="ml-auto"
                    disabled={stale || approve.isPending}
                    onClick={() => approve.mutate(s)}
                  >
                    Approve
                  </Button>
                )}
              </div>
              <div aria-hidden className="mt-2 h-1.5 overflow-hidden rounded-full bg-surface-2">
                <div
                  className={cn('h-full rounded-full', !s.feasible ? 'bg-chart-neutral' : recommended ? 'bg-primary' : 'bg-chart-2')}
                  style={{ width: `${Math.max(3, (100 * cost) / worstCost)}%` }}
                />
              </div>
              <p className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[12px] text-muted-foreground">
                <span>
                  <span className="figure font-semibold text-foreground">{s.metrics.on_time}</span> on time
                </span>
                <span>
                  <span className={cn('figure font-semibold', s.metrics.late > 0 ? 'text-warning' : 'text-foreground')}>{s.metrics.late}</span> late
                </span>
                <span>
                  <span className={cn('figure font-semibold', s.metrics.unfulfilled > 0 ? 'text-danger' : 'text-foreground')}>
                    {s.metrics.unfulfilled}
                  </span>{' '}
                  missed
                </span>
                {!s.feasible && <span className="font-medium text-danger">not workable</span>}
              </p>
            </li>
          )
        })}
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
      {!stale && a.recommended_plan_id && (
        <SafetyEnvelopePanel
          orgId={orgId}
          snapshotHash={a.snapshot_hash}
          incidentUuid={incidentUuid}
          analysisId={a.analysis_id}
          planId={a.recommended_plan_id}
          canRun={canRun}
        />
      )}
      {!stale && <DecisionAi orgId={orgId} analysis={a} canRun={canRun} />}
    </div>
  )
}

function DecisionLog({ orgId, canManage }: { orgId: string; canManage: boolean }) {
  const [open, setOpen] = useState<string | null>(null)
  const log = useQuery({ queryKey: qk.v2.decisions(orgId), queryFn: ({ signal }) => listDecisions(orgId, { signal }), retry: false })
  if (log.isPending) return <LoadingState label="Loading approved plans…" />
  if (log.isError)
    return <ErrorState title="Approved plans could not be loaded" message={aiErrorText(log.error)} onRetry={() => void log.refetch()} />
  if (log.data.length === 0) return <p className="text-[13px] text-muted-foreground">No plan approved yet.</p>
  return (
    <section aria-labelledby="log-h" className="rounded-card border border-border bg-card shadow-card">
      <div className="flex items-baseline justify-between gap-3 px-5 pt-4 pb-2">
        <h2 id="log-h" className="text-[15px] font-semibold">
          Approved plans
        </h2>
        <p className="text-[12px] text-muted-foreground">Append-only record of every approval</p>
      </div>
      <ul className="divide-y divide-border border-t border-border">
        {log.data.map((d) => (
          <li key={d.decision_id}>
            <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-2.5 text-[13px]">
              <span className="flex items-center gap-2 font-medium">
                <CircleCheck aria-hidden className={cn('size-4', d.status === 'APPROVED' ? 'text-success' : 'text-muted-foreground')} />
                #{d.sequence} · {d.plan_id} · {eur(d.objective.amount_minor, d.objective.currency ?? 'EUR')}
              </span>
              <span className="flex flex-wrap items-center gap-3 text-muted-foreground">
                {d.status.toLowerCase()} · {new Date(d.approved_at).toLocaleString()}
                {d.status === 'APPROVED' && (
                  <Button
                    size="sm"
                    variant="outline"
                    aria-expanded={open === d.decision_id}
                    onClick={() => setOpen(open === d.decision_id ? null : d.decision_id)}
                  >
                    Driver links
                  </Button>
                )}
              </span>
            </div>
            {open === d.decision_id && <AckLinks orgId={orgId} decisionId={d.decision_id} canManage={canManage} />}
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
