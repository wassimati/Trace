import { cn } from '@/ui/utils'
import type { ResultOrigin } from './types'

const ORIGIN: Record<ResultOrigin, { label: string; className: string }> = {
  ENGINE: { label: 'Engine result', className: 'border-border text-muted-foreground' },
  FAKE_ENGINE: { label: 'FAKE ENGINE — test data, not a real result', className: 'border-warning bg-warning-soft text-warning' },
  FIXTURE: { label: 'FIXTURE — illustrative, not engine output', className: 'border-warning bg-warning-soft text-warning' },
}

/** Every result shows where its numbers came from; non-ENGINE data is always labelled. */
export function OriginBadge({ origin }: { origin: ResultOrigin }) {
  const o = ORIGIN[origin]
  return (
    <span
      data-testid="origin-badge"
      className={cn('inline-flex items-center rounded border px-2 py-0.5 text-xs font-medium', o.className)}
    >
      {o.label}
    </span>
  )
}
