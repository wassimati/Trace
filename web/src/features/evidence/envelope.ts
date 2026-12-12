import type { ConnectionEnvelope } from '@/api/v2'

/** How much delay a connection takes before the plan's outcome changes, in words. */
export function margin(c: ConnectionEnvelope): string {
  switch (c.status) {
    case 'THRESHOLD':
      return `${c.absorbable_delay_min ?? 0} min`
    case 'LOWER_BOUND':
      return `${c.absorbable_delay_min ?? c.tested_max_delay_min ?? 0}+ min`
    case 'NON_MONOTONE':
      return 'see grid'
    default:
      return '—'
  }
}
