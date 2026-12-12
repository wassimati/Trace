import {
  Activity,
  Bot,
  ChevronsLeft,
  ChevronsRight,
  Database,
  Gavel,
  LayoutDashboard,
  Menu,
  PlayCircle,
  Route,
  TriangleAlert,
  Truck,
  Users,
  X,
  type LucideIcon,
} from 'lucide-react'
import { Dialog } from 'radix-ui'
import { useState } from 'react'
import { Link, Outlet, useLocation } from 'react-router'
import { setDemoMode, useDemoMode } from '@/api/demoMode'
import { getDataMode } from '@/api/mode'
import { AccountBadge } from '@/features/account/AccountBadge'
import { Button } from '@/ui/primitives/button'
import { cn } from '@/ui/utils'
import { DEMO_WORLD_PAGES, DemoWorldNotice } from './DemoWorldNotice'
import { flowStepOf } from './flow'
import { Stepper } from './Stepper'

/**
 * App shell (UI redesign 2026-12, Horizon direction): a compact sidebar on the canvas with grouped
 * navigation, a light top bar with where you are, who you are and the one primary action
 * ("Report incident"), and the incident stepper while a step of the flow is open.
 * Every page is reachable from the menu or the primary action: no hidden screens.
 *
 * `active` says which pages an entry stands for. Most entries are shortcuts (/fleet, /data…)
 * that open a page of the user's organization (/account/orgs/<id>/…), so the highlight follows
 * the organization page that is open, not the shortcut's own path.
 */
type NavEntry = { to: string; label: string; icon: LucideIcon; active: (path: string, tab: string | null) => boolean }

const ORG = /^\/account\/orgs\/[^/]+/
const orgPage = (rest: string) => (path: string) => ORG.test(path) && path.replace(ORG, '') === rest

const SECTIONS: { title: string; items: NavEntry[] }[] = [
  {
    title: 'Operations',
    items: [
      { to: '/overview', label: 'Overview', icon: LayoutDashboard, active: (p) => p === '/overview' },
      { to: '/decisions', label: 'Decisions', icon: Gavel, active: (p) => orgPage('/decisions')(p) || p === '/report' },
      { to: '/resilience', label: 'Resilience', icon: Activity, active: (p) => orgPage('/resilience')(p) },
      {
        to: '/fleet',
        label: 'Network & fleet',
        icon: Truck,
        active: (p) => orgPage('/network')(p) || ['/fleet', '/shipments', '/hubs'].includes(p),
      },
    ],
  },
  {
    title: 'Intelligence',
    items: [{ to: '/ai', label: 'AI transparency', icon: Bot, active: (p) => p === '/ai' || p.startsWith('/ai/') }],
  },
  {
    title: 'Workspace',
    items: [
      { to: '/data', label: 'Data', icon: Database, active: (p) => orgPage('/data')(p) },
      // the account page and a team's members
      { to: '/account', label: 'Team & roles', icon: Users, active: (p) => p === '/account' || orgPage('')(p) },
      { to: '/demo', label: 'Product tour', icon: PlayCircle, active: (p) => p === '/demo' },
    ],
  },
]

/** The nav entry of the page that is open (for the top bar), if any. */
function useCurrentEntry(): { section: string; label: string } | undefined {
  const { pathname, search } = useLocation()
  const tab = new URLSearchParams(search).get('tab')
  for (const section of SECTIONS) {
    const entry = section.items.find((e) => e.active(pathname, tab))
    if (entry) return { section: section.title, label: entry.label }
  }
  return undefined
}

function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <Link
      to="/overview"
      aria-label={compact ? 'TRACE overview' : undefined}
      className="flex items-center gap-2.5 rounded-md text-[15px] font-semibold text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
    >
      <span className="flex size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground shadow-card">
        <Route className="size-4" aria-hidden />
      </span>
      {!compact && <span className="tracking-[0.14em]">TRACE</span>}
    </Link>
  )
}

function NavItem({
  to,
  label,
  icon: Icon,
  active,
  onNavigate,
  compact,
}: NavEntry & { onNavigate?: () => void; compact?: boolean }) {
  const { pathname, search } = useLocation()
  const isActive = active(pathname, new URLSearchParams(search).get('tab'))
  return (
    <Link
      to={to}
      onClick={onNavigate}
      aria-current={isActive ? 'page' : undefined}
      title={compact ? label : undefined}
      className={cn(
        'flex h-9 items-center gap-2.5 rounded-lg border px-2.5 text-[13px] transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none',
        compact && 'justify-center px-0',
        isActive
          ? 'border-border bg-card font-medium text-foreground shadow-card'
          : 'border-transparent text-muted-foreground hover:bg-card/70 hover:text-foreground',
      )}
    >
      <Icon aria-hidden className={cn('size-4 shrink-0', isActive && 'text-primary')} />
      <span className={cn(compact && 'sr-only')}>{label}</span>
    </Link>
  )
}

function MainNav({ onNavigate, compact = false }: { onNavigate?: () => void; compact?: boolean }) {
  return (
    <nav aria-label="Main" className="flex flex-1 flex-col gap-5 overflow-y-auto">
      {SECTIONS.map((section) => (
        <div key={section.title}>
          <p
            className={cn(
              'mb-1.5 px-2.5 text-[11px] font-medium tracking-[0.06em] text-muted-foreground uppercase',
              compact && 'sr-only',
            )}
          >
            {section.title}
          </p>
          <ul className="space-y-0.5">
            {section.items.map((item) => (
              <li key={item.to}>
                <NavItem {...item} onNavigate={onNavigate} compact={compact} />
              </li>
            ))}
          </ul>
        </div>
      ))}
    </nav>
  )
}

function MobileMenu() {
  const [open, setOpen] = useState(false)
  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <Dialog.Trigger
        aria-label="Open menu"
        className="inline-flex size-9 items-center justify-center rounded-lg border border-border bg-card hover:bg-surface-2 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none lg:hidden"
      >
        <Menu aria-hidden className="size-4" />
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="overlay-fade fixed inset-0 z-40 bg-graphite/30" />
        <Dialog.Content className="drawer-left fixed inset-y-0 left-0 z-50 flex w-[17rem] max-w-[85vw] flex-col gap-6 border-r border-border bg-background p-4 shadow-overlay focus:outline-none">
          <div className="flex items-center justify-between">
            <Brand />
            <Dialog.Close
              aria-label="Close menu"
              className="inline-flex size-8 items-center justify-center rounded-lg text-muted-foreground hover:bg-card hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
            >
              <X aria-hidden className="size-4" />
            </Dialog.Close>
          </div>
          <Dialog.Title className="sr-only">Menu</Dialog.Title>
          <Dialog.Description className="sr-only">Pages of TRACE</Dialog.Description>
          <MainNav onNavigate={() => setOpen(false)} />
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

/** On/off switch for demo mode: role="switch", keyboard operable, the state is in words too. */
function DemoSwitch({ compact = false }: { compact?: boolean }) {
  const on = useDemoMode()
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      onClick={() => setDemoMode(!on)}
      title={`Demo mode ${on ? 'on' : 'off'}`}
      className={cn(
        'flex items-center gap-2 rounded-lg px-2 py-1.5 text-[13px] text-muted-foreground hover:bg-surface-2 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none',
        compact && 'justify-center px-0',
      )}
    >
      <span
        aria-hidden
        className={cn(
          'relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors',
          on ? 'bg-primary' : 'bg-border-strong',
        )}
      >
        <span className={cn('size-4 rounded-full bg-card shadow-card transition-transform', on ? 'translate-x-4.5' : 'translate-x-0.5')} />
      </span>
      {/* text only for screen readers on phones: the header must fit 360 px */}
      <span className={cn('sr-only whitespace-nowrap xl:not-sr-only', compact && 'xl:sr-only')}>
        Demo mode <span className="font-medium text-foreground">{on ? 'on' : 'off'}</span>
      </span>
    </button>
  )
}

function DataBanner() {
  const demo = useDemoMode()
  if (demo) {
    return (
      <div
        role="status"
        className="flex shrink-0 items-center justify-center gap-3 border-b border-amber/30 bg-warning-soft px-4 py-1.5 text-[13px] text-warning"
      >
        <span>
          <span className="font-semibold">Demo mode:</span> sample data from the playbook's hand calculation, not a live
          engine run.
        </span>
        <button
          type="button"
          onClick={() => setDemoMode(false)}
          className="rounded font-medium underline underline-offset-2 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
        >
          Turn off
        </button>
      </div>
    )
  }
  if (getDataMode() === 'mock') {
    return (
      <div role="status" className="shrink-0 border-b border-amber/30 bg-warning-soft px-4 py-1.5 text-center text-[13px] text-warning">
        MOCK MODE — showing labelled fixtures, not engine results.
      </div>
    )
  }
  return null
}

const COLLAPSED_KEY = 'trace.sidebar.collapsed'

function useCollapsed(): [boolean, () => void] {
  const [collapsed, set] = useState(() => {
    try {
      return localStorage.getItem(COLLAPSED_KEY) === '1'
    } catch {
      return false
    }
  })
  const toggle = () =>
    set((c) => {
      try {
        localStorage.setItem(COLLAPSED_KEY, c ? '0' : '1')
      } catch {
        /* private mode: the choice lasts for this page only */
      }
      return !c
    })
  return [collapsed, toggle]
}

export function AppShell() {
  const { pathname } = useLocation()
  const step = flowStepOf(pathname)
  const current = useCurrentEntry()
  const [collapsed, toggle] = useCollapsed()
  return (
    <div className="flex h-dvh bg-background">
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-card px-3 py-2 text-sm font-medium focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:ring-2 focus:ring-ring"
      >
        Skip to main content
      </a>
      <aside
        className={cn(
          'hidden shrink-0 flex-col gap-6 border-r border-border px-3 py-4 transition-[width] duration-200 lg:flex',
          collapsed ? 'w-[4.25rem]' : 'w-60',
        )}
      >
        <div className={cn('px-1.5', collapsed && 'flex justify-center px-0')}>
          <Brand compact={collapsed} />
        </div>
        <MainNav compact={collapsed} />
        <button
          type="button"
          onClick={toggle}
          aria-label={collapsed ? 'Expand the menu' : 'Collapse the menu'}
          className={cn(
            'flex items-center gap-2.5 rounded-lg border-t border-border px-2.5 pt-3 pb-1 text-[13px] text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none',
            collapsed && 'justify-center px-0',
          )}
        >
          {collapsed ? <ChevronsRight aria-hidden className="size-4" /> : <ChevronsLeft aria-hidden className="size-4" />}
          {!collapsed && <span>Collapse menu</span>}
        </button>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 shrink-0 items-center gap-3 border-b border-border bg-background px-4 lg:px-6">
          <MobileMenu />
          <span className="lg:hidden">
            <Brand compact />
          </span>
          {current && (
            <p className="hidden min-w-0 truncate text-[13px] text-muted-foreground md:block">
              {current.section}
              <span aria-hidden className="mx-1.5 text-subtle-foreground">
                /
              </span>
              <span className="font-medium text-foreground">{current.label}</span>
            </p>
          )}
          <div className="ml-auto flex min-w-0 items-center gap-1.5 sm:gap-2.5">
            <DemoSwitch />
            <AccountBadge />
            <Button asChild size="sm" className="h-9">
              <Link to="/report">
                <TriangleAlert aria-hidden /> <span className="sr-only sm:not-sr-only">Report incident</span>
              </Link>
            </Button>
          </div>
        </header>
        <DataBanner />
        {step && (
          <div className="relative shrink-0 overflow-x-auto border-b border-border bg-card px-4 py-2 lg:px-6">
            <Stepper current={step.key} runId={step.runId} />
          </div>
        )}
        <main id="main" tabIndex={-1} className="min-h-0 min-w-0 flex-1 overflow-auto focus:outline-none">
          {DEMO_WORLD_PAGES.test(pathname) && <DemoWorldNotice />}
          <Outlet />
        </main>
      </div>
    </div>
  )
}
