import { useQuery } from '@tanstack/react-query'
import { CircleCheck, CircleX, ListTree, LoaderCircle, OctagonAlert, TriangleAlert, type LucideIcon } from 'lucide-react'
import { useEffect, useRef, type ReactNode } from 'react'
import { getRun } from '@/api/client'
import { lastSeq } from '@/api/events'
import type { RunEvent, RunView, ScenarioSummary } from '@/api/types'
import { Button } from '@/ui/primitives/button'
import { EmptyState, ErrorState, LoadingState } from '@/ui/states'
import { StatusLabel } from '@/ui/status-label'
import { cn } from '@/ui/utils'
import {
  EVENT_LABEL,
  SOURCE_LABEL,
  STAGE_LABEL,
  describeTraceError,
  formatEur,
  formatElapsed,
  formatUtcTimestamp,
  runScenarios,
  scenarioForEvent,
  splitReason,
  stepStatus,
  type StepStatus,
} from './eventDisplay'
import { DEFAULT_RETRY_DELAYS_MS, useRunTrace, type TraceTransport } from './useRunTrace'
import { useStaggeredReveal } from './useStaggeredReveal'

const STATUS_STYLE: Record<StepStatus | 'running', { icon: LucideIcon; label: string; tone: string }> = {
  done: { icon: CircleCheck, label: 'Done', tone: 'text-primary' },
  rejected: { icon: CircleX, label: 'Rejected', tone: 'text-danger' },
  failed: { icon: OctagonAlert, label: 'Failed', tone: 'text-danger' },
  warning: { icon: TriangleAlert, label: 'Warning', tone: 'text-warning' },
  running: { icon: LoaderCircle, label: 'Running', tone: 'text-muted-foreground' },
}

interface RunTraceProps {
  runId: string
  /** Shown as "Compare in Scenario Lab" under the evaluated scenarios once the run has finished. */
  onCompare?: () => void
  pollMs?: number
  retryDelaysMs?: readonly number[]
  /** Try the live stream first (default true); polling is the fallback. */
  streaming?: boolean
  /** Pause between steps that arrive in a burst (default 350 ms, 0 in unit tests). */
  revealStepMs?: number
}

/** Agent execution trace: actual RunEvents only, polled until the run ends. Mount with key={runId}. */
export function RunTrace({ runId, onCompare, pollMs, retryDelaysMs, streaming, revealStepMs }: RunTraceProps) {
  const trace = useRunTrace(runId, { pollMs, retryDelaysMs, streaming })
  const maxRetries = (retryDelaysMs ?? DEFAULT_RETRY_DELAYS_MS).length
  const retrying = trace.retryAttempt > 0 ? `Connection problem, retrying (${trace.retryAttempt}/${maxRetries})…` : undefined
  const seq = lastSeq(trace.events)

  // The run view carries scenario labels and exact rejection reasons for event refs.
  const run = useQuery({
    queryKey: ['run', runId],
    queryFn: ({ signal }) => getRun(runId, { signal }),
    enabled: seq > 0,
    retry: false,
  })
  // Follow the trace: fetch the run view again after each new event. The first event enables
  // the query, which fetches on its own; refetching then as well would cancel that request and
  // send a second one, so the labels and reasons would arrive one round trip late.
  const { refetch } = run
  const followedSeq = useRef(0)
  useEffect(() => {
    if (seq === 0) return
    const previous = followedSeq.current
    followedSeq.current = seq
    if (previous > 0) void refetch()
  }, [seq, refetch])

  const scenarios = runScenarios(run.data)
  // A whole run can arrive in under a second: show its steps one by one so people can follow.
  // Only the display is paced; each step keeps its real elapsed time.
  const shown = useStaggeredReveal(trace.events.length, revealStepMs)
  const events = trace.events.slice(0, shown)
  const revealing = shown < trace.events.length
  const last = events.at(-1)

  if (trace.phase === 'loading') return <LoadingState label={retrying ?? 'Loading run events…'} />

  return (
    <div className="space-y-4 p-3">
      {trace.events.length === 0 && trace.phase !== 'error' && (
        <EmptyState icon={ListTree} title="No events yet" description="The run has not reported a step yet." />
      )}

      {events.length > 0 && (
        <ol aria-label="Run trace" className="relative">
          {events.map((event, i) => (
            <TraceStep
              key={`${event.run_id}:${event.seq}`}
              event={event}
              scenario={scenarioForEvent(event, scenarios)}
              startAt={trace.events[0]?.at}
              isLast={i === events.length - 1 && trace.phase !== 'running' && !revealing}
            />
          ))}
          {trace.phase === 'running' && (
            <RunningStep
              stage={last ? STAGE_LABEL[last.stage] : undefined}
              retrying={retrying}
              transport={trace.transport}
            />
          )}
        </ol>
      )}

      {trace.events.length === 0 && trace.phase === 'running' && (
        <ol aria-label="Run trace">
          <RunningStep retrying={retrying} transport={trace.transport} />
        </ol>
      )}

      {trace.phase === 'error' && (
        <ErrorState {...describeTraceError(trace.error)} onRetry={trace.retry} />
      )}

      {trace.phase === 'finished' && !revealing && (
        <ScenarioList run={run.data} scenarios={scenarios} onCompare={onCompare} />
      )}
    </div>
  )
}

function StepShell({
  status,
  isLast,
  children,
}: {
  status: StepStatus | 'running'
  isLast: boolean
  children: ReactNode
}) {
  const { icon: Icon, tone } = STATUS_STYLE[status]
  return (
    <li className="relative flex gap-3 pb-4 last:pb-0" data-status={status}>
      {!isLast && <span aria-hidden className="absolute top-6 bottom-0 left-[9px] w-px bg-border" />}
      <Icon
        aria-hidden
        className={cn('relative mt-0.5 size-[19px] shrink-0 bg-card', tone, status === 'running' && 'animate-spin')}
      />
      <div className="min-w-0 flex-1">{children}</div>
    </li>
  )
}

function TraceStep({
  event,
  scenario,
  startAt,
  isLast,
}: {
  event: RunEvent
  scenario?: ScenarioSummary
  startAt?: string
  isLast: boolean
}) {
  const status = stepStatus(event.type)
  const style = STATUS_STYLE[status]
  return (
    <StepShell status={status} isLast={isLast}>
      <div className="flex items-baseline justify-between gap-2">
        <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{STAGE_LABEL[event.stage]}</p>
        <time
          dateTime={event.at}
          title={`${formatUtcTimestamp(event.at)} (when TRACE ran this step, not simulation time)`}
          className="font-mono text-xs whitespace-nowrap text-muted-foreground"
        >
          {formatElapsed(event.at, startAt)}
        </time>
      </div>
      <p className="text-sm font-medium">
        {EVENT_LABEL[event.type]}
        <span className={cn('ml-2 text-xs font-normal', style.tone)}>{style.label}</span>
      </p>
      <p className="text-sm text-muted-foreground">{event.summary}</p>
      {status === 'rejected' && <RejectionCard event={event} scenario={scenario} />}
    </StepShell>
  )
}

/** The key demo moment: a proposed plan the deterministic engine refused, with the exact reason. */
function RejectionCard({ event, scenario }: { event: RunEvent; scenario?: ScenarioSummary }) {
  const reason = splitReason(scenario?.rejection_reason ?? event.summary)
  const byLlm = scenario?.source === 'LLM'
  return (
    <div className="mt-2 space-y-1 rounded-md border border-danger/30 bg-danger-soft p-3 text-sm" role="note">
      <p className="text-xs font-medium text-danger">
        {byLlm ? 'Proposed by the LLM · rejected by the engine' : 'Rejected by the engine'}
      </p>
      {scenario && <p className="font-medium">{scenario.label}</p>}
      <p>{reason.text}</p>
      {reason.code && <p className="font-mono text-xs text-muted-foreground">{reason.code}</p>}
    </div>
  )
}

const TRANSPORT_LABEL: Record<TraceTransport, string> = {
  stream: 'Live stream',
  polling: 'Polling',
}

function RunningStep({ stage, retrying, transport }: { stage?: string; retrying?: string; transport: TraceTransport }) {
  return (
    <StepShell status="running" isLast>
      <p className="text-sm text-muted-foreground" role="status" aria-live="polite" data-transport={transport}>
        Run in progress{stage ? ` · ${stage}` : ''}. {retrying ?? 'Waiting for the next event…'}
      </p>
      <p className="text-xs text-muted-foreground">{TRANSPORT_LABEL[transport]}</p>
    </StepShell>
  )
}

/** Plain list of evaluated scenarios and their cost. The comparison itself is the Scenario Lab. */
function ScenarioList({
  run,
  scenarios,
  onCompare,
}: {
  run?: RunView
  scenarios: ScenarioSummary[]
  onCompare?: () => void
}) {
  if (scenarios.length === 0) return null
  const recommended = run?.recommendation?.scenario_id
  return (
    <section aria-labelledby="trace-scenarios" className="border-t pt-3">
      <h3 id="trace-scenarios" className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
        Evaluated scenarios
      </h3>
      <ul className="mt-2 divide-y">
        {scenarios.map((s) => (
          <li key={s.scenario_id} className="flex items-start justify-between gap-3 py-2 text-sm">
            <div className="min-w-0">
              <p className="font-medium">{s.label}</p>
              <p className="text-xs text-muted-foreground">
                {SOURCE_LABEL[s.source]}
                {s.origin !== 'ENGINE' && <span className="ml-2 font-mono">{s.origin}</span>}
              </p>
            </div>
            <div className="flex shrink-0 flex-col items-end gap-1">
              {s.feasible ? (
                <span className="font-mono">{formatEur(s.metrics.objective_eur)}</span>
              ) : (
                <StatusLabel status="disrupted">Infeasible</StatusLabel>
              )}
              {s.scenario_id === recommended && <StatusLabel status="recovered">Recommended</StatusLabel>}
            </div>
          </li>
        ))}
      </ul>
      {onCompare && (
        <Button variant="outline" size="sm" className="mt-2 w-full" onClick={onCompare}>
          Compare in Scenario Lab
        </Button>
      )}
    </section>
  )
}
