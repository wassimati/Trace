import { ArrowLeft, ArrowRight, Check } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { Button } from '@/ui/primitives/button'
import { cn } from '@/ui/utils'
import { STEPS, stepPath, type StepKey } from './steps'

/**
 * The four steps as a navigation list. A step is a link once it can be opened (`reachable`);
 * the current one carries aria-current="step".
 */
export function Stepper({ runId, current, reachable }: { runId?: string; current: StepKey; reachable: (key: StepKey) => boolean }) {
  const currentIndex = STEPS.findIndex((s) => s.key === current)
  return (
    <nav aria-label="Steps">
      <ol className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {STEPS.map((step, i) => {
          const isCurrent = step.key === current
          const done = i < currentIndex
          const content = (
            <>
              <span
                aria-hidden
                className={cn(
                  'flex size-6 shrink-0 items-center justify-center rounded-full border text-xs font-semibold',
                  isCurrent && 'border-primary bg-primary text-primary-foreground',
                  done && 'border-primary text-primary',
                  !isCurrent && !done && 'border-border-strong text-muted-foreground',
                )}
              >
                {done ? <Check className="size-3.5" /> : i + 1}
              </span>
              <span className={cn('text-sm', isCurrent ? 'font-semibold' : 'text-muted-foreground')}>{step.label}</span>
            </>
          )
          const base = 'flex items-center gap-2 rounded-md border px-3 py-2'
          return (
            <li key={step.key}>
              {reachable(step.key) && !isCurrent ? (
                <Link
                  to={stepPath(runId, step.key)}
                  className={cn(base, 'border-border-strong bg-card hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none')}
                >
                  {content}
                </Link>
              ) : (
                <span
                  aria-current={isCurrent ? 'step' : undefined}
                  aria-disabled={!isCurrent || undefined}
                  className={cn(base, isCurrent ? 'border-primary bg-primary-soft' : 'border-dashed border-border-strong opacity-70')}
                >
                  {content}
                </span>
              )}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}

/** Back / Next under a step. Next is a link only when the next step can be opened. */
export function StepNav({
  runId,
  current,
  reachable,
  nextHint,
  extra,
}: {
  runId?: string
  current: StepKey
  reachable: (key: StepKey) => boolean
  /** Shown instead of Next when the next step is not ready yet. */
  nextHint?: string
  extra?: ReactNode
}) {
  const i = STEPS.findIndex((s) => s.key === current)
  const prev = STEPS[i - 1]
  const next = STEPS[i + 1]
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border-strong pt-4">
      {prev ? (
        <Button asChild variant="outline">
          <Link to={stepPath(runId, prev.key)}>
            <ArrowLeft aria-hidden /> Back
          </Link>
        </Button>
      ) : (
        <span />
      )}
      <div className="flex flex-wrap items-center gap-3">
        {extra}
        {next &&
          (reachable(next.key) ? (
            <Button asChild>
              <Link to={stepPath(runId, next.key)}>
                Next: {next.label} <ArrowRight aria-hidden />
              </Link>
            </Button>
          ) : (
            nextHint && <span className="text-sm text-muted-foreground">{nextHint}</span>
          ))}
      </div>
    </div>
  )
}
