import { useMutation } from '@tanstack/react-query'
import { ChevronRight, LoaderCircle, MessageCircleQuestion, Truck } from 'lucide-react'
import { useId, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { createRun } from '@/api/client'
import type { ClarificationRequest, RunMode, RunView } from '@/api/types'
import { describeRunError } from '@/features/incident/errorMessage'
import { clarifiedText, recallIncidentText, rememberIncidentText } from '@/features/incident/incidentText'
import { Button } from '@/ui/primitives/button'
import { Label } from '@/ui/primitives/label'
import { ErrorState } from '@/ui/states'
import { cn } from '@/ui/utils'
import { breakdownSentence, formatDuration } from './examples'
import { FleetPanel } from './FleetPanel'
import { truckType, type WorldIndex } from './labels'
import { RunProgress } from './RunProgress'
import { ShortAnswer } from './ShortAnswer'

/** Step 1 with a run: the incident in one sentence, what TRACE is doing, and the fleet. */
export function StepHappened({ runId, run, world }: { runId: string; run: RunView | undefined; world: WorldIndex | undefined }) {
  const incident = run?.incident
  const sentence = incident
    ? breakdownSentence({ truckId: incident.target_vehicle_id, at: incident.at, repairMin: incident.repair_min }, world)
    : recallIncidentText(runId)
  // Once the run is complete the short answer says it all; the incident card and the progress
  // log would only repeat it, so the log folds away under "How TRACE got there".
  const done = run?.status === 'COMPLETED' && run.baseline != null
  const [showLog, setShowLog] = useState(false)
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
      <div className="space-y-6">
        {done ? (
          <ShortAnswer runId={runId} run={run} world={world} />
        ) : (
          <section aria-labelledby="incident-h" className="rounded-lg border border-danger/40 bg-danger-soft p-4">
            <h2 id="incident-h" className="flex items-center gap-2 text-[13px] font-semibold text-danger">
              <Truck className="size-4" aria-hidden /> Incident
            </h2>
            <p className="mt-2 text-[15px] font-medium" data-testid="incident-sentence">
              {sentence || 'Your incident description is being read.'}
            </p>
          </section>
        )}
        {/* One RunProgress for the whole life of the run: re-mounting it would restart its log. */}
        <section aria-labelledby="progress-h" className="rounded-card border border-border bg-card p-4 shadow-card">
          <h2 id="progress-h" className="text-[13px] font-semibold">
            {done ? (
              <button
                type="button"
                aria-expanded={showLog}
                onClick={() => setShowLog(!showLog)}
                className="flex items-center gap-2 rounded-sm focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
              >
                <ChevronRight className={cn('size-4 transition-transform', showLog && 'rotate-90')} aria-hidden />
                How TRACE got there
              </button>
            ) : (
              'What TRACE is doing'
            )}
          </h2>
          <div hidden={done && !showLog} className="mt-3">
            <RunProgress runId={runId} />
          </div>
        </section>
        {run?.status === 'NEEDS_CLARIFICATION' && run.clarification && (
          <GuidedClarification key={runId} runId={runId} clarification={run.clarification} mode={run.mode} world={world} />
        )}
      </div>
      <FleetPanel world={world} highlight={incident?.target_vehicle_id} />
    </div>
  )
}

const REPAIRS = [30, 60, 90, 120, 180, 240]

/**
 * The run could not tell which truck, when, or how long: ask for exactly what is missing, with
 * the real trucks as choices, then start a new run with the answer (a NEEDS_CLARIFICATION run is
 * terminal, docs/api-contracts.md). The answer is added to the original text, which the intake
 * parses ("…Answer to "<question>": truck T-07, at 09:00, repair 90 minutes").
 */
export function GuidedClarification({
  runId,
  clarification,
  mode,
  world,
}: {
  runId: string
  clarification: ClarificationRequest
  mode: RunMode
  world: WorldIndex | undefined
}) {
  const navigate = useNavigate()
  const ids = { heading: useId(), time: useId(), repair: useId() }
  const missing = new Set(clarification.missing_fields)
  const askTruck = missing.has('target_vehicle_id') && clarification.candidate_ids.length > 0
  const [truckId, setTruckId] = useState<string>()
  const [time, setTime] = useState('')
  const [repair, setRepair] = useState<number>()
  const original = recallIncidentText(runId)

  const answer = [
    askTruck && truckId ? `truck ${truckId}` : '',
    missing.has('at') && time ? `at ${time}` : '',
    missing.has('repair_min') && repair ? `repair ${repair} minutes` : '',
  ]
    .filter(Boolean)
    .join(', ')
  const complete = (!askTruck || truckId) && (!missing.has('at') || time) && (!missing.has('repair_min') || repair)

  const start = useMutation({
    mutationFn: (text: string) => createRun(text, { mode, idempotencyKey: crypto.randomUUID() }),
    onSuccess: ({ run_id }, text) => {
      rememberIncidentText(run_id, text)
      navigate(`/guided/${encodeURIComponent(run_id)}/happened`)
    },
  })

  function submit(event: FormEvent) {
    event.preventDefault()
    if (complete && !start.isPending) start.mutate(clarifiedText(original, clarification.question, answer))
  }
  const error = start.isError ? describeRunError(start.error) : null

  return (
    <section aria-labelledby={ids.heading} className="rounded-lg border border-warning/40 bg-warning-soft p-4">
      <h2 id={ids.heading} className="flex items-center gap-2 font-semibold">
        <MessageCircleQuestion className="size-5 text-warning" aria-hidden /> TRACE needs one more detail
      </h2>
      <p className="mt-1 text-[13px]">{clarification.question}</p>
      <form onSubmit={submit} className="mt-4 space-y-4" aria-busy={start.isPending}>
        {askTruck && (
          <fieldset>
            <legend className="mb-2 text-[13px] font-medium">Which truck broke down?</legend>
            <div className="grid gap-2 sm:grid-cols-2">
              {clarification.candidate_ids.map((id) => {
                const truck = world?.truck(id)
                return (
                  <button
                    key={id}
                    type="button"
                    aria-pressed={truckId === id}
                    onClick={() => setTruckId(id)}
                    className={cn(
                      'flex items-start gap-2 rounded-lg border p-3 text-left text-[13px] focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none',
                      truckId === id ? 'border-primary bg-primary-soft' : 'border-border bg-card hover:bg-surface-2',
                    )}
                  >
                    <Truck className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
                    <span>
                      <span className="block font-medium">Truck {id}</span>
                      {truck && (
                        <span className="block text-muted-foreground">
                          {truckType(truck)} · {world!.placeName(truck.location)}
                        </span>
                      )}
                    </span>
                  </button>
                )
              })}
            </div>
          </fieldset>
        )}
        <div className="flex flex-wrap gap-4">
          {missing.has('at') && (
            <div className="space-y-1">
              <Label htmlFor={ids.time}>When did it break down?</Label>
              <input
                id={ids.time}
                type="time"
                value={time}
                onChange={(e) => setTime(e.target.value)}
                className="h-9 rounded-lg border border-input bg-card px-2 font-mono text-[13px] focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
              />
            </div>
          )}
          {missing.has('repair_min') && (
            <div className="space-y-1">
              <Label htmlFor={ids.repair}>How long is the repair?</Label>
              <select
                id={ids.repair}
                value={repair ?? ''}
                onChange={(e) => setRepair(Number(e.target.value) || undefined)}
                className="h-9 rounded-lg border border-input bg-card px-2 text-[13px] focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
              >
                <option value="">Choose…</option>
                {REPAIRS.map((m) => (
                  <option key={m} value={m}>
                    {formatDuration(m)}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>
        {error && <ErrorState title={error.title} message={error.message} code={error.code} />}
        <Button type="submit" disabled={!complete || start.isPending}>
          {start.isPending && <LoaderCircle className="animate-spin" aria-hidden />}
          Check again with this answer
        </Button>
      </form>
    </section>
  )
}
