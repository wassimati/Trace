import { ChevronLeft } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { cn } from '@/ui/utils'

interface PageHeaderProps {
  title: ReactNode
  /** At most one short sentence. Anything longer belongs in an InfoTip or Details. */
  lead?: ReactNode
  /** Main action(s), shown at the right on wide screens. */
  actions?: ReactNode
  /** Link back to the parent page, above the title. */
  back?: { to: string; label: string }
  /** Small chips after the title (origin, role, state). */
  meta?: ReactNode
  className?: string
}

/** Every page starts the same way: a title, one short sentence at most, the next action. */
export function PageHeader({ title, lead, actions, back, meta, className }: PageHeaderProps) {
  return (
    <header className={cn('flex flex-wrap items-end justify-between gap-x-4 gap-y-3', className)}>
      <div className="min-w-0">
        {back && (
          <Link
            to={back.to}
            className="mb-1.5 inline-flex items-center gap-0.5 text-[13px] font-medium text-muted-foreground hover:text-primary"
          >
            <ChevronLeft aria-hidden className="size-4" />
            {back.label}
          </Link>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-[22px] leading-tight font-semibold tracking-tight">{title}</h1>
          {meta}
        </div>
        {lead && <p className="mt-1 text-[13px] text-muted-foreground">{lead}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  )
}

/**
 * The page frame inside the app shell: one width, one padding, one vertical rhythm.
 * `narrow` for forms and reading pages (account, sign-in steps).
 */
export function Page({ children, narrow, className }: { children: ReactNode; narrow?: boolean; className?: string }) {
  return (
    <div className={cn('mx-auto w-full space-y-5 px-4 py-6 sm:px-6 lg:px-8', narrow ? 'max-w-4xl' : 'max-w-[1440px]', className)}>
      {children}
    </div>
  )
}
