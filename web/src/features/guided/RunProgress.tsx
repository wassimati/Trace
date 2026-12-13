import { useQuery } from '@tanstack/react-query'
import { CircleCheck, CircleX, LoaderCircle, TriangleAlert } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { getRun } from '@/api/client'
import { lastSeq } from '@/api/events'
import type { RunEventType } from '@/api/types'
import { formatElapsed } from '@/features/trace/eventDisplay'
import { useRunTrace } from '@/features/trace/useRunTrace'
import { useStaggeredReveal } from '@/features/trace/useStaggeredReveal'
import { ErrorState } from '@/ui/states'
import { describeTraceError, stepStatus } from '@/features/trace/eventDisplay'

/** What TRACE is doing, in plain words, per run event. */
const PLAIN_STEP: Record<RunEventType, string> = {
  RUN_STARTED: 'Started checking',
  INCIDENT_PARSED: 'Understood the incident',
  CLARIFICATION_REQUESTED: 'Needs one more detail',
  IMPACT_COMPUTED: 'Worked out what happens if nothing is done',
  PLAN_PROPOSED: 'Came up with a possible fix',
  PLAN_EVALUATED: 'Tested that fix on the whole network',
  PLAN_REJECTED: 'Threw out a fix that breaks a rule',
  REVISION_REQUESTED: 'Asked for a better fix',
  LLM_DEGRADED: 'AI not available: using TRACE’s own planners',
  RECOMMENDATION_READY: 'Picked the best fix it checked',
  RUN_COMPLETED: 'Done',
  RUN_FAILED: 'Stopped with an error',
  RUN_CANCELLED: 'Cancelled',
}

/**
 * Compact run progress for the guided view: the run's real events as plain sentences, revealed
 * one by one when they arrive in a burst, each with its real elapsed time. Keeps the run view
 * fresh as events arrive (same query key as the rest of the app).
 */
export function RunProgress({ runId, revealStepMs }: { runId: string; revealStepMs?: number }) {
  const trace = useRunTrace(runId)
  const seq = lastSeq(trace.events)
  const run = useQuery({
    queryKey: ['run', runId],
    queryFn: ({ signal }) => getRun(runId, { signal }),
    enabled: seq > 0,
    retry: false,
  })
  const { refetch } = run
  const followed = useRef(0)
  useEffect(() => {
    if (seq === 0) return
    const previous = followed.current
    followed.current = seq
    if (previous > 0) void refetch()
  }, [seq, refetch])

  const shown = useStaggeredReveal(trace.events.length, revealStepMs)
  const events = trace.events.slice(0, shown)
  const busy = trace.phase === 'loading' || trace.phase === 'running' || shown < trace.events.length

  return (
    <div className="space-y-3">
      <ol aria-label="What TRACE did" className="space-y-1.5">
        {events.map((e) => {
          const status = stepStatus(e.type)
          const Icon = status === 'done' ? CircleCheck : status === 'warning' ? TriangleAlert : CircleX
          const tone = status === 'done' ? 'text-recovery' : status === 'warning' ? 'text-warning' : 'text-danger'
          return (
            <li key={e.seq} className="flex items-center gap-2 text-[13px]">
              <Icon className={`size-4 shrink-0 ${tone}`} aria-hidden />
              <span className="flex-1">{PLAIN_STEP[e.type]}</span>
              <time dateTime={e.at} className="font-mono text-xs text-muted-foreground" title="Real time since the start">
                {formatElapsed(e.at, trace.events[0]?.at)}
              </time>
            </li>
          )
        })}
      </ol>
      {busy && trace.phase !== 'error' && (
        <p role="status" className="flex items-center gap-2 text-[13px] text-muted-foreground">
          <LoaderCircle className="size-4 animate-spin" aria-hidden /> TRACE is checking…
        </p>
      )}
      {trace.phase === 'error' && <ErrorState {...describeTraceError(trace.error)} onRetry={trace.retry} />}
    </div>
  )
}
