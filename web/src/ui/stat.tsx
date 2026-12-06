import type { ReactNode } from 'react'
import { cn } from '@/ui/utils'

type Tone = 'neutral' | 'good' | 'warning' | 'critical'

const TONE: Record<Tone, string> = {
  neutral: 'text-foreground',
  good: 'text-success',
  warning: 'text-warning',
  critical: 'text-danger',
}

interface StatProps {
  label: string
  /** A figure from the engine, the API or a labelled fixture. Never a made-up number. */
  value: ReactNode
  /** Small line under the value, e.g. "vs €1,660 with the quick fix". */
  note?: ReactNode
  tone?: Tone
  className?: string
}

/** A number with its label: numbers over adjectives. */
export function Stat({ label, value, note, tone = 'neutral', className }: StatProps) {
  return (
    <div className={cn('min-w-0', className)}>
      <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{label}</p>
      <p className={cn('mt-1 text-2xl font-semibold tabular-nums', TONE[tone])}>{value}</p>
      {note && <p className="mt-0.5 text-sm text-muted-foreground">{note}</p>}
    </div>
  )
}
