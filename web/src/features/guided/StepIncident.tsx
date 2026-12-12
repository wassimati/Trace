import { useMutation } from '@tanstack/react-query'
import { Lightbulb, LoaderCircle, PencilLine, Play, Truck } from 'lucide-react'
import { useId, useState, type FormEvent } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { createRun } from '@/api/client'
import { describeRunError } from '@/features/incident/errorMessage'
import { rememberIncidentText } from '@/features/incident/incidentText'
import { MAX_INCIDENT_CHARS } from '@/features/incident/constants'
import { formatSimTime, isDemoState, isWriteState } from '@/features/overview/demo'
import { Button } from '@/ui/primitives/button'
import { Label } from '@/ui/primitives/label'
import { Textarea } from '@/ui/primitives/textarea'
import { ErrorState } from '@/ui/states'
import { cn } from '@/ui/utils'
import { DEMO_BREAKDOWN, OTHER_EXAMPLES, breakdownSentence, formatDuration, toIncident, type Breakdown } from './examples'
import { truckType, useWorld } from './labels'
import { FleetPanel } from './FleetPanel'

/** "Truck T-07 (refrigerated, at North Hub) breaks down at 08:20; the repair takes 1 h 30 min." */

const parseTime = (hhmm: string) => {
  const [h, m] = hhmm.split(':').map(Number)
  return h! * 60 + m!
}
const REPAIRS = [30, 60, 90, 120, 180, 240]

/** A sentence the intake reads without the AI: "Truck T-07 broke down at 08:20, the repair takes 90 minutes." */
const exampleText = (b: Breakdown) =>
  `Truck ${b.truckId} broke down at ${formatSimTime(b.at)}, the repair takes ${b.repairMin} minutes.`

/** Step 1 before a run exists: choose or describe a truck breakdown, then let TRACE check it. */
export function StepIncident() {
  const navigate = useNavigate()
  const { state } = useLocation()
  const fromDemo = isDemoState(state)
  const { index: world, data } = useWorld()
  const ids = { truck: useId(), time: useId(), repair: useId(), text: useId(), hint: useId(), ai: useId(), aiTitle: useId(), aiHint: useId() }
  const [breakdown, setBreakdown] = useState<Breakdown>(DEMO_BREAKDOWN)
  // From the demo's "Skip": straight to writing the problem down.
  const [ownWords, setOwnWords] = useState(() => isWriteState(state))
  const [text, setText] = useState('')
  const [askAi, setAskAi] = useState(fromDemo)

  const run = useMutation({
    mutationFn: (input: { incident: Breakdown } | { text: string }) =>
      createRun('text' in input ? input.text : toIncident(input.incident), {
        mode: askAi ? 'HYBRID' : 'DETERMINISTIC',
        idempotencyKey: crypto.randomUUID(),
      }),
    onSuccess: ({ run_id }, input) => {
      rememberIncidentText(run_id, 'text' in input ? input.text : breakdownSentence(input.incident, world))
      navigate(`/guided/${encodeURIComponent(run_id)}/happened`)
    },
  })

  const trimmed = text.trim()
  const canSubmit = !run.isPending && (!ownWords || (trimmed.length > 0 && text.length <= MAX_INCIDENT_CHARS))

  function submit(event: FormEvent) {
    event.preventDefault()
    if (canSubmit) run.mutate(ownWords ? { text: trimmed } : { incident: breakdown })
  }

  const error = run.isError ? describeRunError(run.error) : null

  return (
    <form onSubmit={submit} className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_320px]" aria-busy={run.isPending}>
      <div className="space-y-6">
        {!ownWords ? (
          <>
            <section aria-labelledby="chosen-h" className="rounded-lg border border-danger/40 bg-danger-soft p-4">
              <h2 id="chosen-h" className="flex items-center gap-2 text-[13px] font-semibold text-danger">
                <Truck className="size-4" aria-hidden /> Incident to check
              </h2>
              <p className="mt-2 text-[15px] font-medium" data-testid="incident-sentence">
                {breakdownSentence(breakdown, world)}
              </p>
            </section>

            <fieldset className="space-y-2">
              <legend className="text-[13px] font-semibold">Try another incident</legend>
              <div className="grid gap-2 sm:grid-cols-2">
                {[{ breakdown: DEMO_BREAKDOWN, title: 'The demo: a refrigerated truck fails its morning check' }, ...OTHER_EXAMPLES].map(
                  (ex) => {
                    const active =
                      ex.breakdown.truckId === breakdown.truckId &&
                      ex.breakdown.at === breakdown.at &&
                      ex.breakdown.repairMin === breakdown.repairMin
                    return (
                      <button
                        key={`${ex.breakdown.truckId}-${ex.breakdown.at}`}
                        type="button"
                        aria-pressed={active}
                        onClick={() => setBreakdown(ex.breakdown)}
                        className={cn(
                          'rounded-lg border p-3 text-left text-[13px] focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none',
                          active ? 'border-primary bg-primary-soft' : 'border-border bg-card hover:bg-surface-2',
                        )}
                      >
                        <span className="block font-medium">{ex.title}</span>
                        <span className="mt-1 block text-muted-foreground">
                          Truck {ex.breakdown.truckId} · {formatSimTime(ex.breakdown.at)} · repair {formatDuration(ex.breakdown.repairMin)}
                        </span>
                      </button>
                    )
                  },
                )}
              </div>
            </fieldset>

            <fieldset className="grid gap-4 rounded-card border border-border bg-card p-4 shadow-card sm:grid-cols-3">
              <legend className="px-1 text-[13px] font-semibold">Or set it up yourself</legend>
              <div className="space-y-1">
                <Label htmlFor={ids.truck}>Truck</Label>
                <select
                  id={ids.truck}
                  value={breakdown.truckId}
                  onChange={(e) => setBreakdown({ ...breakdown, truckId: e.target.value })}
                  className="h-9 w-full rounded-lg border border-input bg-card px-2 text-[13px] focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                >
                  {(data?.vehicles ?? [{ id: breakdown.truckId }]).map((v) => {
                    const truck = world?.truck(v.id)
                    return (
                      <option key={v.id} value={v.id}>
                        Truck {v.id}
                        {truck ? ` · ${truckType(truck)} · ${world!.placeName(truck.location)}` : ''}
                      </option>
                    )
                  })}
                </select>
              </div>
              <div className="space-y-1">
                <Label htmlFor={ids.time}>Breaks down at</Label>
                <input
                  id={ids.time}
                  type="time"
                  required
                  value={formatSimTime(breakdown.at)}
                  onChange={(e) => e.target.value && setBreakdown({ ...breakdown, at: parseTime(e.target.value) })}
                  className="h-9 w-full rounded-lg border border-input bg-card px-2 font-mono text-[13px] focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor={ids.repair}>Repair takes</Label>
                <select
                  id={ids.repair}
                  value={breakdown.repairMin}
                  onChange={(e) => setBreakdown({ ...breakdown, repairMin: Number(e.target.value) })}
                  className="h-9 w-full rounded-lg border border-input bg-card px-2 text-[13px] focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                >
                  {[...new Set([...REPAIRS, breakdown.repairMin])].sort((a, b) => a - b).map((m) => (
                    <option key={m} value={m}>
                      {formatDuration(m)}
                    </option>
                  ))}
                </select>
              </div>
              <p className="text-[13px] text-muted-foreground sm:col-span-3">
                Problem type: <span className="font-medium text-foreground">breakdown</span>. TRACE models truck
                breakdowns only.
              </p>
            </fieldset>
          </>
        ) : (
          <div className="space-y-2">
            <Label htmlFor={ids.text}>Describe the truck breakdown</Label>
            <Textarea
              id={ids.text}
              value={text}
              onChange={(e) => setText(e.target.value)}
              rows={4}
              aria-describedby={ids.hint}
              placeholder="e.g. T-02 broke down at 10:00, the repair takes 3 hours"
              className="bg-card"
            />
            <p id={ids.hint} className="text-[13px] text-muted-foreground">
              Say which truck, when it broke down and how long the repair takes. TRACE handles truck breakdowns
              only; if something is missing, it asks.
            </p>
            <div className="flex flex-wrap items-center gap-2 pt-1">
              <span className="text-[13px] text-muted-foreground">Not sure what to write? Try:</span>
              {[DEMO_BREAKDOWN, ...OTHER_EXAMPLES.map((e) => e.breakdown)].slice(0, 3).map((b) => {
                const example = exampleText(b)
                return (
                  <button
                    key={example}
                    type="button"
                    onClick={() => setText(example)}
                    className="rounded-full border border-border bg-card px-3 py-1 text-[13px] hover:bg-surface-2 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                  >
                    {example}
                  </button>
                )
              })}
            </div>
          </div>
        )}

        <Button type="button" variant="ghost" size="sm" onClick={() => setOwnWords(!ownWords)}>
          <PencilLine aria-hidden /> {ownWords ? 'Choose from the list instead' : 'Describe it in your own words instead'}
        </Button>

        {/* A card, not a footnote: this choice decides whether the AI proposes plans at all. */}
        <label
          htmlFor={ids.ai}
          className={cn(
            'flex cursor-pointer items-start gap-3 rounded-lg border p-4 has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring',
            askAi ? 'border-primary bg-primary-soft' : 'border-border bg-card hover:bg-surface-2',
          )}
        >
          <input
            id={ids.ai}
            type="checkbox"
            checked={askAi}
            onChange={(e) => setAskAi(e.target.checked)}
            aria-labelledby={ids.aiTitle}
            aria-describedby={ids.aiHint}
            className="mt-0.5 size-5 shrink-0 accent-[var(--trace-primary)] focus-visible:outline-none"
          />
          <Lightbulb className="mt-0.5 size-5 shrink-0 text-primary" aria-hidden />
          <span>
            <span id={ids.aiTitle} className="block font-semibold">
              Also ask the AI for ideas
            </span>
            <span id={ids.aiHint} className="mt-0.5 block text-[13px] text-muted-foreground">
              The AI suggests recovery plans; the engine checks every one before you see it.
            </span>
          </span>
        </label>

        {error && <ErrorState title={error.title} message={error.message} code={error.code} />}

        <div className="flex justify-end">
          <Button type="submit" size="lg" disabled={!canSubmit}>
            {run.isPending ? <LoaderCircle className="animate-spin" aria-hidden /> : <Play aria-hidden />}
            {run.isPending ? 'Starting…' : 'Check this incident'}
          </Button>
        </div>
      </div>

      <FleetPanel world={world} highlight={ownWords ? undefined : breakdown.truckId} />
    </form>
  )
}
