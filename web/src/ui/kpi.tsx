import { CircleAlert, CircleCheck, TriangleAlert, type LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'
import { InfoTip } from '@/ui/info-tip'
import { cn } from '@/ui/utils'

type Tone = 'neutral' | 'good' | 'risk' | 'incident'

/** Meaning is never carried by colour alone: every tone has an icon and the text says it too. */
const TONE: Record<Tone, { text: string; icon?: LucideIcon; label?: string }> = {
  neutral: { text: 'text-foreground' },
  good: { text: 'text-success', icon: CircleCheck, label: 'Good' },
  risk: { text: 'text-warning', icon: TriangleAlert, label: 'At risk' },
  incident: { text: 'text-incident', icon: CircleAlert, label: 'Incident' },
}

interface KpiProps {
  label: string
  /** A figure from the engine, the API or a labelled fixture. Never a made-up number. */
  value: ReactNode
  /** One line under the value: what the number means. */
  explanation: ReactNode
  /** Longer explanation behind the "i" button, when one line is not enough. */
  more?: ReactNode
  tone?: Tone
  /** Small pill after the value, e.g. "98% less". Words, not only a colour. */
  badge?: ReactNode
  /** `card`: its own card (default). `plain`: inside a bigger card, e.g. the KPI strip. */
  frame?: 'card' | 'plain'
  className?: string
}

/** A number with its label and a one-line explanation (KPI strip, plan cards). */
export function Kpi({ label, value, explanation, more, tone = 'neutral', badge, frame = 'card', className }: KpiProps) {
  const t = TONE[tone]
  const Icon = t.icon
  return (
    <div className={cn('min-w-0', frame === 'card' && 'rounded-card border border-border bg-card p-4 shadow-card', className)}>
      <div className="flex items-center gap-1">
        <p className="text-sm font-medium text-muted-foreground">{label}</p>
        {more && <InfoTip label={label}>{more}</InfoTip>}
      </div>
      <p className={cn('mt-2 flex items-center gap-2 text-2xl font-semibold tabular-nums', t.text)}>
        {Icon && <Icon aria-hidden className="size-5 shrink-0" />}
        {Icon && <span className="sr-only">{t.label}: </span>}
        {value}
        {badge && (
          <span className="rounded-full bg-success-soft px-2 py-0.5 text-xs font-medium text-success">{badge}</span>
        )}
      </p>
      <p className="mt-1 text-sm text-muted-foreground">{explanation}</p>
    </div>
  )
}
