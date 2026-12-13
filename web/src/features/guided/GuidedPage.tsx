import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { ArrowRight } from 'lucide-react'
import { Link, Navigate, useParams } from 'react-router'
import { getRun } from '@/api/client'
import { useDocumentTitle } from '@/ui/useDocumentTitle'
import { useWorld } from './labels'
import { StepFixes } from './StepFixes'
import { StepHappened } from './StepHappened'
import { StepImpact } from './StepImpact'
import { StepIncident } from './StepIncident'
import { StepRecommendation } from './StepRecommendation'
import { StepNav, Stepper } from './Stepper'
import { STEPS, isStepKey, stepPath, type StepKey } from './steps'
import { Page } from '@/ui/page-header'

const INTRO: Record<StepKey, string> = {
  happened: 'Tell TRACE which truck broke down; it works out the knock-on effects and the best fix it checked.',
  impact: 'This is what happens to the deliveries if nobody does anything.',
  fixes: 'TRACE tested each fix on the whole network before showing it here.',
  recommendation: 'The fix TRACE recommends, and why you can rely on it.',
}

const START =
  'Tell TRACE which truck broke down. In a few seconds it shows who is affected and the best fix it checked, then walks you through the details.'

/**
 * Guided view (Aya 1): four steps from an incident to a decision, in plain language.
 * /guided is step 1 without a run; /guided/:runId/:step reads one run. Steps 2-4 open once the
 * run is complete. The workspace (/workspace/:runId) shows the same run with every detail.
 */
export function GuidedPage() {
  const { runId, step } = useParams()
  if (runId && !isStepKey(step)) return <Navigate to={stepPath(runId, 'happened')} replace />
  return <Guided runId={runId} step={runId ? (step as StepKey) : 'happened'} />
}

function Guided({ runId, step }: { runId?: string; step: StepKey }) {
  // Before a run exists this page is where a breakdown is declared: say so in its title.
  const label = runId ? STEPS.find((s) => s.key === step)!.label : 'Report a breakdown'
  useDocumentTitle(label)
  const { index: world } = useWorld()
  // Same query key as the rest of the app: step 1's progress keeps it fresh while the run works.
  const run = useQuery({
    queryKey: ['run', runId],
    queryFn: ({ signal }) => getRun(runId!, { signal }),
    enabled: runId !== undefined,
    retry: false,
  })
  const complete = run.data?.status === 'COMPLETED' && run.data.baseline != null
  const reachable = (key: StepKey) => key === 'happened' || (runId !== undefined && complete)

  // Move focus to the step heading when the step changes (keyboard and screen-reader users).
  const heading = useRef<HTMLHeadingElement>(null)
  const first = useRef(true)
  useEffect(() => {
    if (first.current) {
      first.current = false
      return
    }
    heading.current?.focus()
  }, [step, runId])

  const opened = step === 'happened' || complete
  return (
    <Page>
      <Stepper runId={runId} current={step} reachable={reachable} />
      <div>
        <h1 ref={heading} tabIndex={-1} className="text-[22px] leading-tight font-semibold tracking-tight focus:outline-none">
          {label}
        </h1>
        <p className="mt-1 text-[13px] text-muted-foreground">{runId ? INTRO[step] : START}</p>
        {runId && complete && (
          <Link
            to={`/workspace/${encodeURIComponent(runId)}`}
            className="mt-2 inline-flex items-center gap-1 text-[13px] font-medium text-primary underline-offset-4 hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          >
            See every detail in the workspace <ArrowRight className="size-4" aria-hidden />
          </Link>
        )}
        {runId && complete && run.data?.mode === 'HYBRID' && (
          <Link
            to={`/ai/${encodeURIComponent(runId)}`}
            className="mt-2 ml-6 inline-flex items-center gap-1 text-[13px] font-medium text-primary underline-offset-4 hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          >
            What did the AI do? <ArrowRight className="size-4" aria-hidden />
          </Link>
        )}
      </div>

      {!runId && <StepIncident />}
      {/* Keyed by run: a clarification answer opens a new run on this same screen, and its
          progress must start from that run's first event, not continue the previous run's. */}
      {runId && step === 'happened' && <StepHappened key={runId} runId={runId} run={run.data} world={world} />}
      {runId && !opened && (
        <p className="rounded-card border border-border bg-card p-4 text-[13px] text-muted-foreground shadow-card">
          This step opens once TRACE has finished checking the incident (step 1).
        </p>
      )}
      {runId && opened && run.data && step === 'impact' && <StepImpact key={runId} runId={runId} run={run.data} world={world} />}
      {runId && opened && run.data && step === 'fixes' && <StepFixes key={runId} runId={runId} run={run.data} world={world} />}
      {runId && opened && run.data && step === 'recommendation' && (
        <StepRecommendation key={runId} runId={runId} run={run.data} world={world} />
      )}

      {runId && (
        <StepNav
          runId={runId}
          current={step}
          reachable={reachable}
          nextHint={step === 'happened' && run.data?.status !== 'NEEDS_CLARIFICATION' ? 'Next opens when TRACE is done.' : undefined}
        />
      )}
    </Page>
  )
}
