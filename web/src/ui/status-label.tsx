import { CircleCheck, CircleMinus, Info, OctagonAlert, TriangleAlert, type LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/ui/utils'

/**
 * Operational status, from Team Playbook p.9. Colour is never the only signal:
 * every label renders an icon and text.
 */
export type Status = 'disrupted' | 'at-risk' | 'recovered' | 'neutral' | 'info'

const STATUS: Record<Status, { label: string; icon: LucideIcon; className: string }> = {
  disrupted: { label: 'Disrupted', icon: OctagonAlert, className: 'bg-danger-soft text-danger' },
  'at-risk': { label: 'At risk', icon: TriangleAlert, className: 'bg-warning-soft text-warning' },
  recovered: { label: 'Recovered', icon: CircleCheck, className: 'bg-success-soft text-success' },
  neutral: { label: 'Unaffected', icon: CircleMinus, className: 'bg-muted text-neutral-status' },
  info: { label: 'Info', icon: Info, className: 'bg-muted text-info' },
}

interface StatusLabelProps {
  status: Status
  /** Overrides the default text (e.g. "Cancelled" for a neutral status). */
  children?: ReactNode
  className?: string
}

export function StatusLabel({ status, children, className }: StatusLabelProps) {
  const { label, icon: Icon, className: tone } = STATUS[status]
  return (
    <span
      data-status={status}
      className={cn(
        'inline-flex items-center gap-1 rounded-full border border-current/15 px-2 py-0.5 text-xs font-medium',
        tone,
        className,
      )}
    >
      <Icon className="size-3.5 shrink-0" aria-hidden />
      {children ?? label}
    </span>
  )
}
