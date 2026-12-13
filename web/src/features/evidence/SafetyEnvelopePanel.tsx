import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { getAnalysis, startLive, startSafetyEnvelope, type SafetyEnvelope } from '@/api/v2'
import { JobProgress } from '@/features/decision/JobProgress'
import { Button } from '@/ui/primitives/button'
import { SafetyEnvelopeView } from './SafetyEnvelopeView'
import { qk } from '@/api/queryKeys'

const DONE = ['succeeded', 'failed', 'cancelled']

/**
 * "Check safety margins" for one plan of a finished recover analysis (RES-03, D-89). The
 * envelope runs on the worker; its report is read from this analysis' own job result, so it
 * always describes the plan that was asked about.
 */
export function SafetyEnvelopePanel({
  orgId,
  snapshotHash,
  incidentUuid,
  analysisId,
  planId,
  canRun,
}: {
  orgId: string
  snapshotHash: string
  incidentUuid: string
  analysisId: string
  planId: string
  canRun: boolean
}) {
  const [envId, setEnvId] = useState<string | null>(null)
  const job = useQuery({
    queryKey: qk.v2.analysis(orgId, envId),
    queryFn: ({ signal }) => getAnalysis(orgId, envId!, { signal }),
    enabled: envId !== null,
    retry: false,
    // stop on a fetch error too: the page shows it with a retry instead of polling for ever
    refetchInterval: (q) => (q.state.status === 'error' || DONE.includes(q.state.data?.job.status ?? '') ? false : 1000),
  })
  const status = job.data?.job.status
  const start = useMutation({
    mutationFn: () =>
      startLive((n) => startSafetyEnvelope(orgId, snapshotHash, incidentUuid, { analysis_id: analysisId, plan_id: planId }, n)),
    onSuccess: (a) => setEnvId(a.analysis_id),
  })
  const report = (job.data?.job.result as { report?: SafetyEnvelope } | null | undefined)?.report

  if (!canRun && !envId) return null
  return (
    <div className="space-y-3 rounded-card border border-border bg-card p-4 shadow-card">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm">
          <span className="font-medium">How much delay can the recommended plan take?</span>{' '}
          <span className="text-muted-foreground">The engine replays it with later incoming trips at each transfer.</span>
        </p>
        {canRun && (!envId || status === 'failed' || status === 'cancelled') && (
          <Button size="sm" variant="outline" onClick={() => start.mutate()} disabled={start.isPending}>
            Check safety margins
          </Button>
        )}
      </div>
      {start.isError && (
        <p role="alert" className="text-sm text-destructive">
          The check could not start: {start.error.message}
        </p>
      )}
      {job.data && !DONE.includes(job.data.job.status) && (
        <JobProgress orgId={orgId} job={job.data.job} label="Checking safety margins…" canCancel={canRun} onCancelled={() => void job.refetch()} />
      )}
      {status === 'failed' && (
        <p role="alert" className="text-sm text-destructive">
          The check failed: {job.data?.job.error_message ?? job.data?.job.error_code}
        </p>
      )}
      {status === 'cancelled' && <p className="text-sm text-muted-foreground">The check was cancelled.</p>}
      {job.isError && (
        <p role="alert" className="text-sm text-destructive">
          The check could not be loaded: {job.error.message}{' '}
          <button type="button" className="underline" onClick={() => void job.refetch()}>
            Try again
          </button>
        </p>
      )}
      {status === 'succeeded' && report && <SafetyEnvelopeView envelope={report} />}
    </div>
  )
}
