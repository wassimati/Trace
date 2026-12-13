import { Route } from 'lucide-react'
import { Link, Outlet, useLocation } from 'react-router'
import { buttonVariants } from '@/ui/primitives/button'

/**
 * Pages open to everyone (Aya 1): the welcome page and sign-in. No app menu here: the app
 * itself starts after signing in, like most SaaS products.
 */
export function PublicLayout() {
  const onSignIn = useLocation().pathname === '/signin'
  return (
    <div className="flex min-h-dvh flex-col bg-background text-foreground">
      <a
        href="#main"
        className="sr-only rounded-md bg-card px-3 py-2 focus:not-sr-only focus:absolute focus:top-3 focus:left-3 focus:z-50"
      >
        Skip to main content
      </a>
      <header className="mx-auto flex w-full max-w-6xl items-center justify-between px-4 py-4 sm:px-6 sm:py-5">
        <Link
          to="/"
          className="flex items-center gap-2.5 rounded-md text-[15px] font-semibold text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
        >
          <span className="flex size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground shadow-card">
            <Route className="size-4" aria-hidden />
          </span>
          <span className="tracking-[0.14em]">TRACE</span>
        </Link>
        {!onSignIn && (
          <Link
            to="/signin"
            className={buttonVariants({
              variant: 'outline',
              size: 'sm',
              className: 'h-9',
            })}
          >
            Sign in
          </Link>
        )}
      </header>
      <main id="main" className="flex-1">
        <Outlet />
      </main>
      <footer className="mx-auto w-full max-w-6xl border-t border-border px-4 py-5 text-center text-[12px] text-muted-foreground sm:px-6 sm:text-left">
        TRACE · synthetic data only, no real company or person
      </footer>
    </div>
  )
}
