import { useQuery } from '@tanstack/react-query'
import { isPractice } from '@/api/practice'
import { getMe, listOrgs } from '@/api/v2'
import { ME_KEY, ORGS_KEY } from './keys'

/** The organization the user last opened in this tab (set by the header badge, TEN-01). */
export const SCOPE_KEY = 'trace.org'

/**
 * Who is signed in and which organization they are working in: the one remembered for this
 * tab, else their first. Same rule as the header badge (AccountBadge), so every page agrees.
 * `real` is false for practice accounts (sample people, local data) and while signed out.
 */
export function useCurrentOrg() {
  const me = useQuery({ queryKey: ME_KEY, queryFn: ({ signal }) => getMe({ signal }), retry: false })
  const orgs = useQuery({
    queryKey: ORGS_KEY,
    queryFn: ({ signal }) => listOrgs({ signal }),
    retry: false,
    enabled: me.isSuccess,
  })
  const wanted = sessionStorage.getItem(SCOPE_KEY)
  const org = orgs.data?.find((o) => o.org_id === wanted) ?? orgs.data?.[0]
  const permissions = (org && me.data?.memberships.find((m) => m.org_id === org.org_id)?.permissions) || []
  return {
    me,
    orgs,
    org,
    permissions,
    pending: me.isPending || (me.isSuccess && orgs.isPending),
    real: me.isSuccess && !isPractice(),
  }
}
