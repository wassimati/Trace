import { useId, type ReactNode } from 'react'
import { cn } from '@/ui/utils'

interface CardProps {
  /** Card heading. Also names the region for screen readers. */
  title?: string
  /** One plain line under the title: what this card shows. */
  subtitle?: ReactNode
  /** Controls at the right of the header (a link, a toggle). */
  actions?: ReactNode
  children?: ReactNode
  className?: string
  /** Padding of the body; `none` for tables and charts that bleed to the edge. */
  padding?: 'default' | 'none'
}

/** White rounded card on the stone canvas: thin border, soft shadow, generous spacing. */
export function Card({ title, subtitle, actions, children, className, padding = 'default' }: CardProps) {
  const headingId = useId()
  return (
    <section
      aria-labelledby={title ? headingId : undefined}
      className={cn('flex min-w-0 flex-col rounded-card border border-border bg-card shadow-card', className)}
    >
      {(title || actions) && (
        <header className="flex items-start justify-between gap-4 px-5 pt-5">
          <div className="min-w-0">
            {title && (
              <h2 id={headingId} className="text-base font-semibold">
                {title}
              </h2>
            )}
            {subtitle && <p className="mt-0.5 text-sm text-muted-foreground">{subtitle}</p>}
          </div>
          {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={cn('min-h-0 flex-1', padding === 'default' && 'p-5', padding === 'none' && 'pt-3')}>{children}</div>
    </section>
  )
}
