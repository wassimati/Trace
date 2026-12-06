import { useMutation } from '@tanstack/react-query'
import { FileText, LoaderCircle, Truck } from 'lucide-react'
import { useId, useState, type FormEvent, type KeyboardEvent } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { isDemoState } from '@/features/overview/demo'
import { useDocumentTitle } from '@/ui/useDocumentTitle'
import { createRun } from '@/api/client'
import type { RunMode } from '@/api/types'
import { Button } from '@/ui/primitives/button'
import { Label } from '@/ui/primitives/label'
import { RadioGroup, RadioGroupItem } from '@/ui/primitives/radio-group'
import { Textarea } from '@/ui/primitives/textarea'
import { ErrorState } from '@/ui/states'
import { DEMO_INCIDENT_TEXT, MAX_INCIDENT_CHARS } from './constants'
import { describeRunError } from './errorMessage'
import { rememberIncidentText } from './incidentText'

const MODES: { value: RunMode; label: string; description: string }[] = [
  {
    value: 'DETERMINISTIC',
    label: 'Deterministic',
    description: 'Engine baseline, greedy and search plans only. No AI calls.',
  },
  {
    value: 'HYBRID',
    label: 'Hybrid',
    description: 'Also asks the LLM to propose plans. The engine still checks every plan.',
  },
]

export function IncidentIntake() {
  useDocumentTitle('Incident form')
  const navigate = useNavigate()
  // "Try the demo incident" (Overview, empty workspace) arrives with the demo loaded. The demo
  // story includes an LLM proposal, so it selects Hybrid; the user can still switch.
  const fromDemo = isDemoState(useLocation().state)
  const [text, setText] = useState(fromDemo ? DEMO_INCIDENT_TEXT : '')
  const [mode, setMode] = useState<RunMode>(fromDemo ? 'HYBRID' : 'DETERMINISTIC')
  const ids = { text: useId(), hint: useId(), count: useId() }

  const run = useMutation({
    mutationFn: (input: { text: string; mode: RunMode }) =>
      createRun(input.text, { mode: input.mode, idempotencyKey: crypto.randomUUID() }),
    onSuccess: ({ run_id }, input) => {
      rememberIncidentText(run_id, input.text)
      navigate(`/workspace/${encodeURIComponent(run_id)}`)
    },
  })

  const trimmed = text.trim()
  const tooLong = text.length > MAX_INCIDENT_CHARS
  const canSubmit = trimmed.length > 0 && !tooLong && !run.isPending

  function submit(event?: FormEvent) {
    event?.preventDefault()
    if (!canSubmit) return
    run.mutate({ text: trimmed, mode })
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) submit()
  }

  const error = run.isError ? describeRunError(run.error) : null

  return (
    <div className="mx-auto max-w-2xl px-6 py-10">
      <div className="border-b border-border-strong pb-4">
        <p className="text-xs font-semibold tracking-wider text-muted-foreground uppercase">Incident form</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-tight">Report an incident</h1>
        <p className="mt-2 text-muted-foreground">
          Describe the disruption in plain English. TRACE computes its impact and evaluates recovery plans.
        </p>
      </div>

      <form
        onSubmit={submit}
        className="mt-8 overflow-hidden rounded-md border border-border-strong bg-card"
        aria-busy={run.isPending}
      >
        <div className="flex items-center gap-2 border-b border-border-strong bg-panel-header px-6 py-2 text-xs font-semibold tracking-wider uppercase">
          <FileText className="size-4 text-muted-foreground" aria-hidden /> Incident
        </div>
        <div className="space-y-6 p-6">
        <div className="space-y-2">
          <div className="flex items-end justify-between gap-4">
            <Label htmlFor={ids.text}>Incident description</Label>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => setText(DEMO_INCIDENT_TEXT)}
              disabled={run.isPending}
            >
              <Truck aria-hidden />
              Load demo incident
            </Button>
          </div>
          <Textarea
            id={ids.text}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={onKeyDown}
            rows={5}
            placeholder="e.g. Truck T-07 failed its refrigeration check at 08:20; repair takes about 90 minutes."
            aria-describedby={`${ids.hint} ${ids.count}`}
            aria-invalid={tooLong || undefined}
            readOnly={run.isPending}
            className="min-h-32 resize-y"
          />
          <div className="flex justify-between gap-4 text-xs text-muted-foreground">
            <p id={ids.hint}>Include the vehicle, the time and how long the repair takes. Ctrl+Enter submits.</p>
            <p id={ids.count} className={tooLong ? 'font-medium text-danger' : 'font-mono'}>
              {text.length}/{MAX_INCIDENT_CHARS}
              {tooLong && ' — too long'}
            </p>
          </div>
        </div>

        <fieldset className="space-y-3">
          <legend className="text-sm font-medium">Planning mode</legend>
          <RadioGroup
            value={mode}
            onValueChange={(v) => setMode(v as RunMode)}
            disabled={run.isPending}
            className="gap-2"
          >
            {MODES.map((m) => {
              const itemId = `${ids.text}-${m.value}`
              return (
                <Label
                  key={m.value}
                  htmlFor={itemId}
                  className="flex cursor-pointer items-start gap-3 rounded-md border p-3 font-normal leading-normal has-[[data-state=checked]]:border-primary has-[[data-state=checked]]:bg-primary-soft"
                >
                  <RadioGroupItem id={itemId} value={m.value} className="mt-0.5" />
                  <span>
                    <span className="block text-sm font-medium">{m.label}</span>
                    <span className="block text-sm text-muted-foreground">{m.description}</span>
                  </span>
                </Label>
              )
            })}
          </RadioGroup>
        </fieldset>

        {error && <ErrorState title={error.title} message={error.message} code={error.code} />}

        <div className="flex justify-end">
          <Button type="submit" disabled={!canSubmit}>
            {run.isPending && <LoaderCircle className="animate-spin" aria-hidden />}
            {run.isPending ? 'Starting run…' : 'Analyse incident'}
          </Button>
        </div>
        </div>
      </form>
    </div>
  )
}
