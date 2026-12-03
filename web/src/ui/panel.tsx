import { useId, type ReactNode } from 'react'
import { cn } from '@/ui/utils'

interface PanelProps {
  title: string
  /** Optional anchor id, e.g. a scroll target. */
  id?: string
  /** Optional controls shown at the right of the panel header. */
  actions?: ReactNode
  children?: ReactNode
  className?: string
}

/** Bordered workspace region with a labelled header. Thin border, no shadow. */
export function Panel({ title, id, actions, children, className }: PanelProps) {
  const headingId = useId()
  return (
    <section
      id={id}
      tabIndex={id ? -1 : undefined}
      aria-labelledby={headingId}
      className={cn('flex min-h-0 flex-col overflow-hidden rounded-md border bg-card', className)}
    >
      <header className="flex h-10 shrink-0 items-center justify-between border-b px-3">
        <h2 id={headingId} className="text-sm font-semibold">
          {title}
        </h2>
        {actions}
      </header>
      <div className="min-h-0 flex-1 overflow-auto">{children}</div>
    </section>
  )
}
