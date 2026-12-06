import { useQuery } from '@tanstack/react-query'
import { Navigate, Outlet, useLocation } from 'react-router'
import { isDemoMode } from '@/api/demoMode'
import { isPractice } from '@/api/practice'
import { getMe } from '@/api/v2'
import { ME_KEY } from '@/features/account/keys'
import { LoadingState } from '@/ui/states'

/** Where to go back to after signing in (this tab only). */
export const NEXT_KEY = 'trace.next'

/**
 * The app needs a signed-in user (a real account, or practice mode with sample data). Only
 * Home, the demo tour, the sign-in pages and driver links are open to everyone. A visitor who
 * is not signed in is sent to "Your team" and comes back to the page after signing in.
 */
export function RequireSignIn() {
  const location = useLocation()
  // practice mode and demo mode are known at once (no waiting); demo mode has no accounts
  const practice = isPractice() || isDemoMode()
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
    return <Navigate to="/account" replace state={{ signInFirst: true }} />
  }
  return <Outlet />
}
