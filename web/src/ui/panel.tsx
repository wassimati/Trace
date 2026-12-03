import type { LucideIcon } from 'lucide-react'
import { useId, type ReactNode } from 'react'
import { cn } from '@/ui/utils'

interface PanelProps {
  title: string
  /** Optional icon shown before the title. */
  icon?: LucideIcon
  /** Optional anchor id, e.g. a scroll target. */
  id?: string
  /** Optional controls shown at the right of the panel header. */
  actions?: ReactNode
  children?: ReactNode
  className?: string
}

/** Workspace region with a labelled header band. Solid surfaces, outlines, no shadow. */
export function Panel({ title, icon: Icon, id, actions, children, className }: PanelProps) {
  const headingId = useId()
  return (
    <section
      id={id}
      tabIndex={id ? -1 : undefined}
      aria-labelledby={headingId}
      className={cn('flex min-h-0 flex-col overflow-hidden rounded-md border border-border-strong bg-card', className)}
    >
      <header className="flex h-10 shrink-0 items-center justify-between border-b border-border-strong bg-panel-header px-3">
        <h2 id={headingId} className="flex items-center gap-2 text-xs font-semibold tracking-wider uppercase">
          {Icon && <Icon className="size-4 text-muted-foreground" aria-hidden />}
          {title}
        </h2>
        {actions}
      </header>
      <div className="min-h-0 flex-1 overflow-auto">{children}</div>
    </section>
  )
}
