import { useMutation, useQuery } from '@tanstack/react-query'
import { LoaderCircle, MessageCircleQuestion } from 'lucide-react'
import { useId, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { createRun, getRun } from '@/api/client'
import type { ClarificationRequest, RunMode } from '@/api/types'
import { Button } from '@/ui/primitives/button'
import { Label } from '@/ui/primitives/label'
import { RadioGroup, RadioGroupItem } from '@/ui/primitives/radio-group'
import { Textarea } from '@/ui/primitives/textarea'
import { ErrorState } from '@/ui/states'
import { MAX_INCIDENT_CHARS } from './constants'
import { describeRunError } from './errorMessage'
import { clarifiedText, recallIncidentText, rememberIncidentText } from './incidentText'

/**
 * Clarification flow (FE-03). Per docs/api-contracts.md a run with status NEEDS_CLARIFICATION
 * is terminal: the client answers by starting a NEW run with clarified text. Shows nothing
 * unless the run view reports NEEDS_CLARIFICATION with a clarification request.
 */
export function Clarification({ runId }: { runId: string }) {
  // Same query key as the trace, which refetches it as events arrive.
  const run = useQuery({ queryKey: ['run', runId], queryFn: ({ signal }) => getRun(runId, { signal }), retry: false })
  const view = run.data
  if (view?.status !== 'NEEDS_CLARIFICATION' || !view.clarification) return null
  return <ClarificationForm runId={runId} clarification={view.clarification} mode={view.mode} />
}

interface ClarificationFormProps {
  runId: string
  clarification: ClarificationRequest
  /** The new run keeps the planning mode of the run that asked. */
  mode: RunMode
}

export function ClarificationForm({ runId, clarification, mode }: ClarificationFormProps) {
  const navigate = useNavigate()
  const ids = { heading: useId(), text: useId(), hint: useId(), preview: useId(), choice: useId() }
  const [text, setText] = useState(() => recallIncidentText(runId))
  const [answer, setAnswer] = useState<string | undefined>()
  const candidates = clarification.candidate_ids
  const composed = clarifiedText(text, clarification.question, answer)

  const start = useMutation({
    mutationFn: (incidentText: string) => createRun(incidentText, { mode, idempotencyKey: crypto.randomUUID() }),
    onSuccess: ({ run_id }, incidentText) => {
      rememberIncidentText(run_id, incidentText)
      navigate(`/workspace/${encodeURIComponent(run_id)}`)
    },
  })

  const needsChoice = candidates.length > 0 && !answer
  const tooLong = composed.length > MAX_INCIDENT_CHARS
  const canSubmit = text.trim().length > 0 && !needsChoice && !tooLong && !start.isPending

  function submit(event: FormEvent) {
    event.preventDefault()
    if (canSubmit) start.mutate(composed)
  }

  const error = start.isError ? describeRunError(start.error) : null

  return (
    <section
      aria-labelledby={ids.heading}
      className="shrink-0 rounded-lg border border-warning/40 bg-warning-soft/40 p-4"
    >
      <h2 id={ids.heading} className="flex items-center gap-2 text-[13px] font-semibold">
        <MessageCircleQuestion className="size-4 text-warning" aria-hidden />
        Clarification needed
      </h2>
      <p className="mt-2 text-[13px]">{clarification.question}</p>
      {clarification.missing_fields.length > 0 && (
        <p className="mt-1 text-xs text-muted-foreground">
          Missing: <span className="font-mono">{clarification.missing_fields.join(', ')}</span>
        </p>
      )}

      <form onSubmit={submit} className="mt-4 space-y-4" aria-busy={start.isPending}>
        {candidates.length > 0 && (
          <fieldset className="space-y-2">
            <legend className="text-[13px] font-medium">Choose one</legend>
            <RadioGroup
              value={answer ?? ''}
              onValueChange={setAnswer}
              disabled={start.isPending}
              className="flex flex-wrap gap-2"
            >
              {candidates.map((id) => {
                const itemId = `${ids.choice}-${id}`
                return (
                  <Label
                    key={id}
                    htmlFor={itemId}
                    className="flex cursor-pointer items-center gap-2 rounded-lg border bg-card px-3 py-2 font-mono font-normal has-[[data-state=checked]]:border-primary has-[[data-state=checked]]:bg-primary-soft"
                  >
                    <RadioGroupItem id={itemId} value={id} />
                    {id}
                  </Label>
                )
              })}
            </RadioGroup>
          </fieldset>
        )}

        <div className="space-y-2">
          <Label htmlFor={ids.text}>Incident description</Label>
          <Textarea
            id={ids.text}
            value={text}
            onChange={(e) => setText(e.target.value)}
            rows={3}
            aria-describedby={ids.hint}
            readOnly={start.isPending}
            className="bg-card"
          />
          <p id={ids.hint} className="text-xs text-muted-foreground">
            {text ? 'Your original description. Edit it if needed.' : 'Describe the incident again.'} This run stops here;
            your answer starts a new run.
          </p>
        </div>

        <div className="space-y-1">
          <p id={ids.preview} className="text-xs font-medium text-muted-foreground">
            Text that will be sent
          </p>
          <pre
            aria-labelledby={ids.preview}
            className="rounded-lg border bg-card p-2 font-mono text-xs whitespace-pre-wrap"
          >
            {composed || '—'}
          </pre>
          {tooLong && (
            <p className="text-xs font-medium text-danger">
              {composed.length}/{MAX_INCIDENT_CHARS} characters — too long
            </p>
          )}
        </div>

        {error && <ErrorState title={error.title} message={error.message} code={error.code} />}

        <div className="flex justify-end">
          <Button type="submit" disabled={!canSubmit}>
            {start.isPending && <LoaderCircle className="animate-spin" aria-hidden />}
            {start.isPending ? 'Starting run…' : 'Start new run with this answer'}
          </Button>
        </div>
      </form>
    </section>
  )
}
