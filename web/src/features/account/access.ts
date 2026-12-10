import type { MembershipView } from '@/api/types'
import sampleNetwork from './sampleNetwork.json'

const SITE_NAMES = new Map(sampleNetwork.sites.map((s) => [s.id, s.name]))

/** A site's name when it is one of the demo network's sites, otherwise its id. */
export function siteName(id: string): string {
  return SITE_NAMES.get(id) ?? id
}

export function moneyLimit(m: MembershipView['approval_limit']): string | null {
  if (!m) return null
  return new Intl.NumberFormat('en-IE', {
    style: 'currency',
    currency: m.currency ?? 'EUR',
  }).format(m.amount_minor / 100)
}

/** Where and how far a membership reaches, in words: "North Hub only · can approve up to €500.00". */
export function reachText(m: Pick<MembershipView, 'site_ids' | 'approval_limit'>): string {
  const parts = [m.site_ids?.length ? `${m.site_ids.map(siteName).join(', ')} only` : 'All sites']
  const limit = moneyLimit(m.approval_limit)
  if (limit) parts.push(`can approve up to ${limit}`)
  return parts.join(' · ')
}
