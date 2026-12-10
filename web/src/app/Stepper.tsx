import { Check } from 'lucide-react'
import { Link } from 'react-router'
import { FLOW, flowPath, type FlowKey } from './flow'
import { cn } from '@/ui/utils'

interface StepperProps {
  current: FlowKey
  /** The run the steps belong to; without one, only step 1 can be opened. */
  runId?: string
  className?: string
}

/**
 * The incident flow as a visible stepper: 1 Report incident → 2 See the impact → 3 Compare
 * plans → 4 Approve & proof. Done steps show a check (not only a colour); the current one is
 * marked aria-current="step"; steps that need a run are not links until there is one.
 */
export function Stepper({ current, runId, className }: StepperProps) {
  const currentIndex = FLOW.findIndex((s) => s.key === current)
  return (
    <nav aria-label="Incident steps" className={className}>
      <ol className="flex items-center gap-2">
        {FLOW.map((step, i) => {
          const isCurrent = step.key === current
          const done = i < currentIndex
          const reachable = step.key === 'report' || Boolean(runId)
          const body = (
            <>
              <span
                aria-hidden
                className={cn(
                  'flex size-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold',
                  isCurrent && 'bg-primary text-primary-foreground',
                  done && 'bg-sage-light text-graphite',
                  !isCurrent && !done && 'border border-border-strong text-muted-foreground',
                )}
              >
                {done ? <Check className="size-3.5" /> : i + 1}
              </span>
              <span className={cn('text-sm whitespace-nowrap', isCurrent ? 'font-semibold text-foreground' : 'text-muted-foreground')}>
                {step.label}
              </span>
              {done && <span className="sr-only">(done)</span>}
            </>
          )
          const base = 'flex items-center gap-2 rounded-full px-2 py-1'
          return (
            <li key={step.key} className="flex items-center gap-2">
              {i > 0 && <span aria-hidden className={cn('h-px w-6', i <= currentIndex ? 'bg-primary' : 'bg-border-strong')} />}
              {isCurrent || !reachable ? (
                <span aria-current={isCurrent ? 'step' : undefined} className={cn(base, !reachable && 'opacity-60')}>
                  {body}
                </span>
              ) : (
                <Link
                  to={flowPath(step.key, runId)}
                  className={cn(base, 'hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none')}
                >
                  {body}
                </Link>
              )}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}
