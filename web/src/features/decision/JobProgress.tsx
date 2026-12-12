import { useMutation } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { cancelJob, watchJob, type JobEvent } from '@/api/v2'
import type { JobView } from '@/api/types'
import { Button } from '@/ui/primitives/button'

/**
 * Live progress of a running job (PLT-03): the server's own messages over Server-Sent Events,
 * with a Cancel button for people who may run analyses. Polling the job stays the source of
 * truth for its status; the stream only makes the waiting readable.
 */
export function JobProgress({
  orgId,
  job,
  label,
  canCancel,
  onCancelled,
}: {
  orgId: string
  job: JobView
  label: string
  canCancel: boolean
  onCancelled?: () => void
}) {
  const [last, setLast] = useState<JobEvent | null>(null)
  useEffect(() => watchJob(orgId, job.job_id, setLast), [orgId, job.job_id])
  const cancel = useMutation({ mutationFn: () => cancelJob(orgId, job.job_id), onSuccess: () => onCancelled?.() })
  const progress = last?.progress ?? job.progress ?? null
  const asked = job.cancel_requested || cancel.isSuccess || last?.type === 'CANCEL_REQUESTED'
  return (
    <div role="status" aria-live="polite" className="mt-3 space-y-2 rounded-md border border-border bg-background px-4 py-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <span className="font-medium">
          {label}
          {progress !== null && ` ${Math.round(progress * 100)}%`}
        </span>
        {canCancel && (
          <Button size="sm" variant="outline" disabled={asked || cancel.isPending} onClick={() => cancel.mutate()}>
            {asked ? 'Stopping…' : 'Cancel'}
          </Button>
        )}
      </div>
      {progress !== null && (
        <div className="h-1.5 overflow-hidden rounded bg-muted" aria-hidden>
          <div className="h-full bg-primary transition-all" style={{ width: `${Math.max(2, Math.round(progress * 100))}%` }} />
        </div>
      )}
      {last?.message && <p className="text-xs text-muted-foreground">{last.message}</p>}
      {job.status === 'queued' && !last && <p className="text-xs text-muted-foreground">Waiting for a free worker…</p>}
      {cancel.isError && (
        <p role="alert" className="text-xs text-destructive">
          Could not cancel: {cancel.error.message}
        </p>
      )}
    </div>
  )
}
