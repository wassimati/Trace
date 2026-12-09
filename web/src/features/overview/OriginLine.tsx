import { BadgeCheck, FlaskConical } from 'lucide-react'
import type { ResultOrigin } from '@/api/types'
import { cn } from '@/ui/utils'

/**
 * Honesty rule (CLAUDE.md §4): every result says where it comes from. Only ENGINE results are
 * presented as computed; anything else is labelled as sample data, with an icon and words.
 */
export function OriginLine({ origin, className }: { origin: ResultOrigin; className?: string }) {
  const engine = origin === 'ENGINE'
  const Icon = engine ? BadgeCheck : FlaskConical
  return (
    <p className={cn('flex items-center gap-1.5 text-xs text-muted-foreground', className)}>
      <Icon aria-hidden className={cn('size-3.5 shrink-0', engine ? 'text-success' : 'text-warning')} />
      {engine ? 'Computed by the simulation engine' : 'Sample data (not a live engine run)'}
    </p>
  )
}
