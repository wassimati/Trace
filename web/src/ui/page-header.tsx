import type { ReactNode } from 'react'
import { cn } from '@/ui/utils'

interface PageHeaderProps {
  title: string
  /** At most one short sentence. Anything longer belongs in an InfoTip or Details. */
  lead?: string
  /** Main action(s), shown at the right on wide screens. */
  actions?: ReactNode
  className?: string
}

/** Every page starts the same way: a title, one short sentence at most, the next action. */
export function PageHeader({ title, lead, actions, className }: PageHeaderProps) {
  return (
    <header className={cn('flex flex-wrap items-end justify-between gap-4', className)}>
      <div className="min-w-0">
        <h1 className="text-[22px] leading-tight font-semibold tracking-tight">{title}</h1>
        {lead && <p className="mt-1 text-[13px] text-muted-foreground">{lead}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  )
}
