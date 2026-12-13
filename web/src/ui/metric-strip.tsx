import type { ReactNode } from 'react'
import { InfoTip } from '@/ui/info-tip'
import { cn } from '@/ui/utils'

/** Accent bar colour per metric (the meaning is in the label; the bar only groups visually). */
const ACCENT = {
  primary: 'before:bg-primary',
  teal: 'before:bg-teal',
  warning: 'before:bg-amber',
  danger: 'before:bg-danger-fill',
  info: 'before:bg-info-fill',
  neutral: 'before:bg-border-strong',
} as const

export interface Metric {
  label: string
  /** A figure from the API, the engine or a labelled fixture. Never an invented number or trend. */
  value: ReactNode
  /** What the number counts, in a few words. */
  note?: ReactNode
  more?: ReactNode
  accent?: keyof typeof ACCENT
  /** Optional link or action under the value (e.g. "Open"). */
  action?: ReactNode
}

/**
 * The KPI strip: one card, metrics separated by thin coloured accents (Horizon layout).
 * Wraps to 3 columns on tablets and 2 on phones; numbers use tabular figures.
 */
export function MetricStrip({ metrics, label, className }: { metrics: Metric[]; label: string; className?: string }) {
  return (
    <section aria-label={label} className={cn('rounded-card border border-border bg-card shadow-card', className)}>
      <dl className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-[repeat(var(--n),minmax(0,1fr))]" style={{ ['--n' as string]: metrics.length }}>
        {metrics.map((m) => (
          <div
            key={m.label}
            className={cn(
              'relative min-w-0 px-4 py-3.5 sm:px-5 sm:py-4 before:absolute before:top-4 before:bottom-4 before:left-0 before:w-[3px] before:rounded-full',
              ACCENT[m.accent ?? 'neutral'],
            )}
          >
            <dt className="flex items-center gap-1 text-[13px] text-muted-foreground">
              {m.label}
              {m.more && <InfoTip label={m.label}>{m.more}</InfoTip>}
            </dt>
            <dd className="figure mt-1 text-[22px] leading-7 font-semibold text-foreground sm:mt-1.5 sm:text-[26px] sm:leading-8">{m.value}</dd>
            {m.note && <dd className="mt-0.5 text-[12px] text-muted-foreground">{m.note}</dd>}
            {m.action && <dd className="mt-1.5 text-[13px]">{m.action}</dd>}
          </div>
        ))}
      </dl>
    </section>
  )
}
