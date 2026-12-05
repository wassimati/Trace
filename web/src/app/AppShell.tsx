import { Route } from 'lucide-react'
import { NavLink, Outlet, matchPath, useLocation, useNavigate } from 'react-router'
import { dataMode } from '@/api/mode'
import { setExpertView, useExpertView } from '@/state/viewMode'
import { cn } from '@/ui/utils'

const NAV = [
  { to: '/', label: 'Overview', end: true, expert: false },
  { to: '/demo', label: 'Demo', end: false, expert: false },
  { to: '/guided', label: 'Handle an incident', end: false, expert: false },
  { to: '/incident', label: 'Incident form', end: false, expert: true },
  { to: '/workspace', label: 'Workspace', end: false, expert: true },
]

export function AppShell() {
  const expert = useExpertView()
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
              {NAV.filter((item) => expert || !item.expert).map((item) => (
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
          <span className="ml-auto text-xs text-on-graphite-muted">Semicolon Logistics (fictional)</span>
          <ExpertSwitch expert={expert} />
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

/**
 * Expert view on/off. On a run, it also switches screens: the guided steps of a run and its
 * workspace show the same run, so the run stays open either way.
 */
function ExpertSwitch({ expert }: { expert: boolean }) {
  const { pathname } = useLocation()
  const navigate = useNavigate()
  function toggle() {
    const next = !expert
    setExpertView(next)
    const guided = matchPath('/guided/:runId/*', pathname)
    const workspace = matchPath('/workspace/:runId', pathname)
    if (next && guided?.params.runId) navigate(`/workspace/${encodeURIComponent(guided.params.runId)}`)
    if (!next && workspace?.params.runId) navigate(`/guided/${encodeURIComponent(workspace.params.runId)}/happened`)
  }
  return (
    <button
      type="button"
      role="switch"
      aria-checked={expert}
      onClick={toggle}
      className="flex items-center gap-2 rounded-md px-2 py-1 text-sm text-on-graphite-muted hover:text-on-graphite focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
    >
      <span
        aria-hidden
        className={cn(
          'relative inline-flex h-5 w-9 shrink-0 items-center rounded-full border transition-colors',
          expert ? 'border-recovery-line bg-recovery-line' : 'border-on-graphite-muted bg-graphite-raised',
        )}
      >
        <span className={cn('size-3.5 rounded-full bg-on-graphite transition-transform', expert ? 'translate-x-4.5' : 'translate-x-0.5')} />
      </span>
      Technical view
    </button>
  )
}
