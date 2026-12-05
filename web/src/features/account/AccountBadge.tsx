import { useQuery } from '@tanstack/react-query'
import { UserRound } from 'lucide-react'
import { Link, useMatch } from 'react-router'
import { isPractice } from '@/api/practice'
import { getMe, listOrgs } from '@/api/v2'
import { ME_KEY, ORGS_KEY } from './keys'

const SCOPE_KEY = 'trace.org'

/**
 * Who is signed in and which organization they are working in (TEN-01, Aya 1). The
 * organization in the address (/account/orgs/<id>/...) becomes the current one and is
 * remembered for this tab. Signed out, the header keeps the demo's fictional company name.
 */
export function AccountBadge() {
  const routeOrg = useMatch('/account/orgs/:orgId/*')?.params.orgId
  const me = useQuery({ queryKey: ME_KEY, queryFn: ({ signal }) => getMe({ signal }), retry: false })
  const orgs = useQuery({
    queryKey: ORGS_KEY,
    queryFn: ({ signal }) => listOrgs({ signal }),
    retry: false,
    enabled: me.isSuccess,
  })

  if (!me.isSuccess) {
    return <span className="text-xs text-on-graphite-muted">Semicolon Logistics (fictional)</span>
  }
  if (routeOrg) sessionStorage.setItem(SCOPE_KEY, routeOrg)
  const wanted = routeOrg ?? sessionStorage.getItem(SCOPE_KEY)
  const org = orgs.data?.find((o) => o.org_id === wanted) ?? orgs.data?.[0]

  return (
    <Link
      to={org ? `/account/orgs/${org.org_id}` : '/account'}
      className="flex items-center gap-2 rounded-md px-2 py-1 text-xs text-on-graphite-muted hover:bg-graphite-raised hover:text-on-graphite focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
    >
      <UserRound aria-hidden className="size-4" />
      <span>
        <span className="font-medium text-on-graphite">{me.data.display_name}</span>
        {org && <span> · {org.name}</span>}
        {isPractice() && <span> (practice)</span>}
      </span>
    </Link>
  )
}
