import { useQuery } from '@tanstack/react-query'
import { UserRound, Users } from 'lucide-react'
import { Link, useLocation, useMatch } from 'react-router'
import { isPractice } from '@/api/practice'
import { getMe, listOrgs } from '@/api/v2'
import { ME_KEY, ORGS_KEY } from './keys'
import { roleName } from './roles'
import { SCOPE_KEY } from './useCurrentOrg'

/**
 * Who is signed in and which organization they are working in (TEN-01, Aya 1). The
 * organization in the address (/account/orgs/<id>/...) becomes the current one and is
 * remembered for this tab. Signed out, the header keeps the demo's fictional company name.
 */
export function AccountBadge() {
  const routeOrg = useMatch('/account/orgs/:orgId/*')?.params.orgId
  const here = useLocation().pathname
  const me = useQuery({
    queryKey: ME_KEY,
    queryFn: ({ signal }) => getMe({ signal }),
    retry: false,
  })
  const orgs = useQuery({
    queryKey: ORGS_KEY,
    queryFn: ({ signal }) => listOrgs({ signal }),
    retry: false,
    enabled: me.isSuccess,
  })

  if (!me.isSuccess) {
    return <span className="text-xs text-muted-foreground">Semicolon Logistics (fictional)</span>
  }
  if (routeOrg) sessionStorage.setItem(SCOPE_KEY, routeOrg)
  const wanted = routeOrg ?? sessionStorage.getItem(SCOPE_KEY)
  const org = orgs.data?.find((o) => o.org_id === wanted) ?? orgs.data?.[0]

  const role = org ? roleName(me.data.memberships.find((m) => m.org_id === org.org_id)?.permissions ?? []) : null

  return (
    <span className="flex items-center gap-1">
      <Link
        to={org ? `/account/orgs/${org.org_id}` : '/account'}
        className="flex items-center gap-2 rounded-lg px-2 py-1 text-xs text-muted-foreground hover:bg-surface-2 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
      >
        <span aria-hidden className="flex size-7 items-center justify-center rounded-full border border-border bg-card">
          <UserRound className="size-3.5" />
        </span>
        <span className="sr-only whitespace-nowrap xl:not-sr-only">
          <span className="font-medium text-foreground">{me.data.display_name}</span>
          {org && <span> · {org.name}</span>}
          {role && <span> · {role}</span>}
          {isPractice() && <span> (practice)</span>}
        </span>
      </Link>
      {isPractice() && (
        <Link
          to="/signin"
          state={{ back: here }}
          aria-label="Switch person"
          title="Switch person"
          className="rounded-lg p-1.5 text-muted-foreground hover:bg-surface-2 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
        >
          <Users aria-hidden className="size-4" />
        </Link>
      )}
    </span>
  )
}
