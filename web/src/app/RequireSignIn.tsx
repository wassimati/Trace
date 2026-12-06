import { useQuery } from '@tanstack/react-query'
import { Navigate, Outlet, useLocation } from 'react-router'
import { isPractice } from '@/api/practice'
import { getMe } from '@/api/v2'
import { ME_KEY } from '@/features/account/keys'
import { LoadingState } from '@/ui/states'

/** Where to go back to after signing in (this tab only). */
export const NEXT_KEY = 'trace.next'

/**
 * The app needs a signed-in user (a real account, or a practice account with sample people),
 * also in demo mode. Only the welcome page, sign-in and driver links are open to everyone. A
 * visitor who is not signed in is sent to sign in and comes back to the page afterwards.
 */
export function RequireSignIn() {
  const location = useLocation()
  // a practice account is known at once (no waiting)
  const practice = isPractice()
  const me = useQuery({
    queryKey: ME_KEY,
    queryFn: ({ signal }) => getMe({ signal }),
    retry: false,
    enabled: !practice,
  })
  if (practice) return <Outlet />
  if (me.isPending) return <LoadingState label="Checking whether you are signed in…" />
  if (me.isError) {
    sessionStorage.setItem(NEXT_KEY, location.pathname + location.search)
    return <Navigate to="/signin" replace state={{ signInFirst: true }} />
  }
  return <Outlet />
}
