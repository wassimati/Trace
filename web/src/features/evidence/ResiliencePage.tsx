import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { ApiRequestError } from '@/api/client'
import { isPractice } from '@/api/practice'
import {
  getAnalysis,
  getMe,
  getRobustness,
  getSafetyEnvelope,
  getVulnerabilities,
  listIncidents,
  listSnapshots,
  startLive,
  startReport,
} from '@/api/v2'
import { ME_KEY } from '@/features/account/keys'
import { JobProgress } from '@/features/decision/JobProgress'
import { Button } from '@/ui/primitives/button'
import { ErrorState, LoadingState } from '@/ui/states'
import { useDocumentTitle } from '@/ui/useDocumentTitle'
import { RobustnessView } from './RobustnessView'
import { SafetyEnvelopeView } from './SafetyEnvelopeView'
import { VulnerabilityView } from './VulnerabilityView'
import { qk } from '@/api/queryKeys'

const DONE = ['succeeded', 'failed', 'cancelled']
const notFound = (e: unknown) => e instanceof ApiRequestError && e.status === 404
const message = (e: unknown) => (e instanceof Error ? e.message : String(e))

/** Polls one analysis job until it ends; returns its status and error text. */
function useJob(orgId: string, analysisId: string | null) {
  return useQuery({
    queryKey: qk.v2.analysis(orgId, analysisId),
    queryFn: ({ signal }) => getAnalysis(orgId, analysisId!, { signal }),
    enabled: analysisId !== null,
    retry: false,
    // stop on a fetch error too: the page shows it with a retry instead of polling for ever
    refetchInterval: (q) => (q.state.status === 'error' || DONE.includes(q.state.data?.job.status ?? '') ? false : 1000),
  })
}

/**
 * Resilience (RES-05, Aya 2): run the N-1 scan of the active snapshot and the robustness grid of
 * one incident on the worker, then show the stored engine reports. Every figure comes from the
 * API; nothing is computed or invented here.
 */
export function ResiliencePage() {
  const { orgId = '' } = useParams()
  useDocumentTitle('Resilience')
  const qc = useQueryClient()
  const practice = isPractice()
  const me = useQuery({ queryKey: ME_KEY, queryFn: ({ signal }) => getMe({ signal }), retry: false })
  const canRun = (me.data?.memberships.find((m) => m.org_id === orgId)?.permissions ?? []).includes('analysis:run')

  const snapshots = useQuery({
    queryKey: qk.v2.snapshots(orgId),
    queryFn: ({ signal }) => listSnapshots(orgId, { signal }),
    retry: false,
    enabled: !practice,
  })
  const active = snapshots.data?.find((s) => s.active)

  const vulns = useQuery({
    queryKey: qk.v2.vulnerabilities(orgId),
    queryFn: ({ signal }) => getVulnerabilities(orgId, { signal }),
    retry: false,
    enabled: !practice,
  })
  const envelope = useQuery({
    queryKey: qk.v2.safetyEnvelope(orgId),
    queryFn: ({ signal }) => getSafetyEnvelope(orgId, { signal }),
    retry: false,
    enabled: !practice,
  })
  const [scanId, setScanId] = useState<string | null>(null)
  const scanJob = useJob(orgId, scanId)
  const scan = useMutation({
    // a failed or cancelled earlier run is skipped, so the button always starts a live scan
    mutationFn: () => startLive((n) => startReport(orgId, 'n1_scan', active!.content_hash, undefined, n)),
    onSuccess: (a) => setScanId(a.analysis_id),
  })
  const scanStatus = scanJob.data?.job.status
  useEffect(() => {
    if (scanStatus === 'succeeded') void qc.invalidateQueries({ queryKey: qk.v2.vulnerabilities(orgId) })
  }, [scanStatus, qc, orgId])

  const incidents = useQuery({
    queryKey: qk.v2.incidents(orgId),
    queryFn: ({ signal }) => listIncidents(orgId, { signal }),
    retry: false,
    enabled: !practice,
  })
  const [incident, setIncident] = useState('')
  const [robustId, setRobustId] = useState<string | null>(null)
  const robustJob = useJob(orgId, robustId)
  const robust = useMutation({
    mutationFn: () => startLive((n) => startReport(orgId, 'robustness', active!.content_hash, incident, n)),
    onSuccess: (a) => setRobustId(a.analysis_id),
  })
  const robustReport = useQuery({
    queryKey: qk.v2.robustness(orgId, robustId),
    queryFn: ({ signal }) => getRobustness(orgId, robustId!, { signal }),
    enabled: robustJob.data?.job.status === 'succeeded',
    retry: false,
  })

  return (
    <div className="mx-auto max-w-5xl space-y-8 px-6 py-8">
      <div>
        <Link to={`/account/orgs/${encodeURIComponent(orgId)}`} className="text-sm font-medium text-primary hover:underline">
          Back to your team
        </Link>
        <h1 className="mt-2 text-2xl font-semibold">Resilience</h1>
        <p className="text-sm text-muted-foreground">
          Find the trucks and drivers your day depends on most, and check how a plan holds up if an incident lasts
          longer than expected. Every figure is computed by the simulation engine on your active network snapshot.
        </p>
      </div>

      {practice ? (
        <p role="status" className="rounded border border-border p-3 text-sm">
          Resilience reports need the real API: practice mode has no engine runs.
        </p>
      ) : snapshots.isLoading ? (
        <LoadingState label="Loading your network" />
      ) : snapshots.isError ? (
        <ErrorState title="Could not load your network" message={snapshots.error.message} onRetry={() => void snapshots.refetch()} />
      ) : !active ? (
        <p role="status" className="rounded border border-border p-3 text-sm">
          No active network snapshot yet. Activate one on the Data page first.
        </p>
      ) : (
        <>
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-3">
              {canRun ? (
                <Button onClick={() => scan.mutate()} disabled={scan.isPending || (scanId !== null && !DONE.includes(scanStatus ?? ''))}>
                  Scan for weak spots
                </Button>
              ) : me.isPending ? null : me.isError ? (
                // RES-05 review: without /me the page cannot know the permissions; it must not
                // claim the user lacks one
                <p role="alert" className="text-sm text-danger">
                  Your permissions could not be loaded: {message(me.error)}{' '}
                  <Button variant="outline" size="sm" onClick={() => void me.refetch()}>
                    Try again
                  </Button>
                </p>
              ) : (
                <p role="note" className="text-sm text-muted-foreground">
                  You can read the reports. Running a scan or a duration check needs the "run analyses" permission
                  (analysis:run): ask an admin of your team.
                </p>
              )}
              {scanStatus === 'cancelled' && <span className="text-sm text-muted-foreground">Scan cancelled.</span>}
              {scanJob.isError && (
                <span role="alert" className="text-sm text-danger">
                  The scan could not be loaded: {message(scanJob.error)}{' '}
                  <button type="button" className="underline" onClick={() => void scanJob.refetch()}>
                    Try again
                  </button>
                </span>
              )}
              {scanStatus === 'failed' && (
                <span role="alert" className="text-sm text-danger">
                  Scan failed: {scanJob.data?.job.error_message ?? scanJob.data?.job.error_code}
                </span>
              )}
              {scan.isError && (
                <span role="alert" className="text-sm text-danger">
                  {message(scan.error)}
                </span>
              )}
            </div>
            {scanJob.data && !DONE.includes(scanJob.data.job.status) && (
              <JobProgress
                orgId={orgId}
                job={scanJob.data.job}
                label="Scanning for weak spots…"
                canCancel={canRun}
                onCancelled={() => void scanJob.refetch()}
              />
            )}
            {vulns.data ? (
              <VulnerabilityView report={vulns.data} />
            ) : vulns.isError && !notFound(vulns.error) ? (
              <p role="alert" className="text-sm text-danger">
                {message(vulns.error)}
              </p>
            ) : (
              !vulns.isLoading && <p className="text-sm text-muted-foreground">No scan of this snapshot yet.</p>
            )}
          </div>

          {canRun && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-end gap-3">
                <label className="text-sm">
                  <span className="block font-medium">Incident</span>
                  <select
                    className="mt-1 rounded border border-border bg-background px-2 py-1"
                    value={incident}
                    onChange={(e) => setIncident(e.target.value)}
                  >
                    <option value="">Choose an incident</option>
                    {(incidents.data ?? []).map((i) => (
                      <option key={i.incident_uuid} value={i.incident_uuid}>
                        {String(i.draft.kind ?? 'Incident')} {String(i.draft.subject_id ?? '')} at {String(i.draft.at_min ?? '')} min
                      </option>
                    ))}
                  </select>
                </label>
                <Button
                  onClick={() => robust.mutate()}
                  disabled={!incident || robust.isPending || (robustId !== null && !DONE.includes(robustJob.data?.job.status ?? ''))}
                >
                  Check durations
                </Button>
                {(robustJob.isError || robustReport.isError) && (
                  <span role="alert" className="text-sm text-danger">
                    {message(robustJob.error ?? robustReport.error)}{' '}
                    <button
                      type="button"
                      className="underline"
                      onClick={() => void (robustJob.isError ? robustJob.refetch() : robustReport.refetch())}
                    >
                      Try again
                    </button>
                  </span>
                )}
                {robustJob.data?.job.status === 'cancelled' && (
                  <span className="text-sm text-muted-foreground">Check cancelled.</span>
                )}
                {robustJob.data?.job.status === 'failed' && (
                  <span role="alert" className="text-sm text-danger">
                    Check failed: {robustJob.data.job.error_message ?? robustJob.data.job.error_code}
                  </span>
                )}
                {robust.isError && (
                  <span role="alert" className="text-sm text-danger">
                    {message(robust.error)}
                  </span>
                )}
              </div>
              {robustJob.data && !DONE.includes(robustJob.data.job.status) && (
                <JobProgress
                  orgId={orgId}
                  job={robustJob.data.job}
                  label="Checking durations…"
                  canCancel={canRun}
                  onCancelled={() => void robustJob.refetch()}
                />
              )}
              {robustReport.data && <RobustnessView report={robustReport.data} />}
            </div>
          )}

          <div className="space-y-3">
            {envelope.data ? (
              <SafetyEnvelopeView envelope={envelope.data} />
            ) : envelope.isError && !notFound(envelope.error) ? (
              <p role="alert" className="text-sm text-danger">
                {message(envelope.error)}
              </p>
            ) : (
              !envelope.isLoading && (
                <div>
                  <h2 className="text-lg font-semibold">Safety margins</h2>
                  <p className="text-sm text-muted-foreground">
                    No safety-margin check on this snapshot yet. Start one from a checked incident on the{' '}
                    <Link to={`/account/orgs/${encodeURIComponent(orgId)}/decisions`} className="font-medium text-primary hover:underline">
                      Decisions page
                    </Link>{' '}
                    ("Check safety margins").
                  </p>
                </div>
              )
            )}
          </div>
        </>
      )}
    </div>
  )
}
