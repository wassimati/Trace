import { Info } from 'lucide-react'
import { Link } from 'react-router'
import { useCurrentOrg } from '@/features/account/useCurrentOrg'

/** Pages that always show TRACE's demo company, whatever organization the user is in. */
export const DEMO_WORLD_PAGES = /^\/(guided|incident|workspace|ai)(\/|$)/

/**
 * Shown above the demo-company pages for people signed in to a real organization (audit
 * 2026-12-12): those pages run on Semicolon Logistics, a fictional company, never on the
 * organization's own network, so they must say so and point to the organization's pages.
 */
export function DemoWorldNotice() {
  const { org, real } = useCurrentOrg()
  if (!real || !org) return null
  const base = `/account/orgs/${encodeURIComponent(org.org_id)}`
  return (
    <div
      role="note"
      className="flex flex-wrap items-center gap-x-2 gap-y-1 border-b border-border bg-muted px-6 py-2 text-sm text-muted-foreground"
    >
      <Info aria-hidden className="size-4 shrink-0" />
      <span>
        This page uses TRACE's demo company, Semicolon Logistics (fictional), not the network of{' '}
        <span className="font-medium text-foreground">{org.name}</span>.
      </span>
      <Link to={`${base}/decisions`} className="font-medium text-primary hover:underline">
        Open {org.name}'s decisions
      </Link>
    </div>
  )
}
