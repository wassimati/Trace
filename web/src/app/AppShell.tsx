import { NavLink, Outlet } from 'react-router'
import { dataMode } from '@/api/mode'
import { cn } from '@/ui/utils'

const NAV = [
  { to: '/', label: 'Overview', end: true },
  { to: '/incident', label: 'New incident', end: false },
  { to: '/workspace', label: 'Workspace', end: false },
]

export function AppShell() {
  return (
    <div className="flex h-screen flex-col">
      <header className="shrink-0 border-b bg-card">
        <div className="flex h-12 items-center gap-8 px-4">
          <span className="text-sm font-semibold tracking-[0.2em]">TRACE</span>
          <nav aria-label="Main">
            <ul className="flex items-center gap-1">
              {NAV.map((item) => (
                <li key={item.to}>
                  <NavLink
                    to={item.to}
                    end={item.end}
                    className={({ isActive }) =>
                      cn(
                        'rounded-md px-3 py-1.5 text-sm transition-colors',
                        isActive
                          ? 'bg-primary-soft font-medium text-primary'
                          : 'text-muted-foreground hover:bg-muted hover:text-foreground',
                      )
                    }
                  >
                    {item.label}
                  </NavLink>
                </li>
              ))}
            </ul>
          </nav>
          <span className="ml-auto text-xs text-muted-foreground">The Semicolons</span>
        </div>
      </header>
      {dataMode === 'mock' && (
        <div role="status" className="shrink-0 bg-warning-soft px-4 py-1.5 text-center text-sm text-warning">
          MOCK MODE — showing labelled fixtures, not engine results.
        </div>
      )}
      <main className="min-h-0 flex-1 overflow-auto">
        <Outlet />
      </main>
    </div>
  )
}
