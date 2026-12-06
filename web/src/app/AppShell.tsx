import { Route } from 'lucide-react'
import { NavLink, Outlet } from 'react-router'
import { dataMode } from '@/api/mode'
import { AccountBadge } from '@/features/account/AccountBadge'
import { cn } from '@/ui/utils'

/**
 * Every page is always in the menu: no hidden screens. "Report a breakdown" is the one place to
 * declare an incident; its result links to the workspace for every detail.
 */
const NAV = [
  { to: '/', label: 'Home', end: true },
  { to: '/demo', label: 'Demo', end: false },
  { to: '/guided', label: 'Report a breakdown', end: false },
  { to: '/workspace', label: 'Workspace', end: false },
  { to: '/ai', label: 'The AI, honestly', end: false },
  { to: '/account', label: 'Your team', end: false },
]

export function AppShell() {
  return (
    <div className="flex h-screen flex-col">
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-card px-3 py-2 text-sm font-medium focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:ring-2 focus:ring-ring"
      >
        Skip to main content
      </a>
      <header className="shrink-0 bg-graphite text-on-graphite">
        <div className="flex h-12 items-center gap-8 px-4">
          <span className="flex items-center gap-2 text-sm font-semibold tracking-[0.2em]">
            <Route className="size-4 text-recovery-line" aria-hidden />
            TRACE
          </span>
          <nav aria-label="Main">
            <ul className="flex items-center gap-1">
              {NAV.map((item) => (
                <li key={item.to}>
                  <NavLink
                    to={item.to}
                    end={item.end}
                    className={({ isActive }) =>
                      cn(
                        'rounded-md px-3 py-1.5 text-sm transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none',
                        isActive
                          ? 'bg-graphite-raised font-medium text-on-graphite'
                          : 'text-on-graphite-muted hover:bg-graphite-raised hover:text-on-graphite',
                      )
                    }
                  >
                    {item.label}
                  </NavLink>
                </li>
              ))}
            </ul>
          </nav>
          <div className="ml-auto">
            <AccountBadge />
          </div>
        </div>
      </header>
      {dataMode === 'mock' && (
        <div role="status" className="shrink-0 bg-warning-soft px-4 py-1.5 text-center text-sm text-warning">
          MOCK MODE — showing labelled fixtures, not engine results.
        </div>
      )}
      <main id="main" tabIndex={-1} className="min-h-0 flex-1 overflow-auto focus:outline-none">
        <Outlet />
      </main>
    </div>
  )
}
