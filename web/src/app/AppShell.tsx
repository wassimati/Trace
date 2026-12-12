import {
  Activity,
  Bot,
  Database,
  Gavel,
  LayoutDashboard,
  Menu,
  Package,
  PlayCircle,
  Route,
  TriangleAlert,
  Truck,
  Users,
  Warehouse,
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
 * App shell (Aya 1, UI rebuild): white sidebar, top bar with the date, the demo-mode switch and
 * the one primary action ("Report incident"), and the incident stepper while a step of the
 * flow is open. Every page is in the menu: no hidden screens.
 */
/**
 * `active` says which pages an entry stands for. Most entries are shortcuts (/fleet, /data…)
 * that open a page of the user's organization (/account/orgs/<id>/…), so the highlight follows
 * the organization page that is open, not the shortcut's own path.
 */
type NavEntry = { to: string; label: string; icon: LucideIcon; active: (path: string, tab: string | null) => boolean }

const ORG = /^\/account\/orgs\/[^/]+/
const orgPage = (rest: string) => (path: string) => ORG.test(path) && path.replace(ORG, '') === rest
const networkTab = (tab: string) => (path: string, t: string | null) => orgPage('/network')(path) && t === tab

const SECTIONS: { title?: string; items: NavEntry[] }[] = [
  {
    items: [
      { to: '/overview', label: 'Overview', icon: LayoutDashboard, active: (p) => p === '/overview' },
      { to: '/report', label: 'Report incident', icon: TriangleAlert, active: (p) => p === '/report' },
      { to: '/decisions', label: 'Decisions', icon: Gavel, active: (p) => orgPage('/decisions')(p) },
      { to: '/resilience', label: 'Resilience', icon: Activity, active: (p) => orgPage('/resilience')(p) },
    ],
  },
  {
    title: 'Network',
    items: [
      { to: '/fleet', label: 'Fleet', icon: Truck, active: networkTab('vehicles') },
      { to: '/shipments', label: 'Shipments', icon: Package, active: networkTab('shipments') },
      { to: '/hubs', label: 'Hubs', icon: Warehouse, active: (p, t) => networkTab('sites')(p, t) || (orgPage('/network')(p) && t === null) },
      { to: '/data', label: 'Data', icon: Database, active: (p) => orgPage('/data')(p) },
    ],
  },
  {
    title: 'More',
    items: [
      { to: '/ai', label: 'The AI, honestly', icon: Bot, active: (p) => p === '/ai' || p.startsWith('/ai/') },
      {
        to: '/account',
        label: 'Your team',
        icon: Users,
        // the account page, a team's members, and the network page's other tabs
        active: (p, t) =>
          p === '/account' || orgPage('')(p) || (orgPage('/network')(p) && !['vehicles', 'shipments', 'sites'].includes(t ?? '')),
      },
      { to: '/demo', label: '1-minute demo', icon: PlayCircle, active: (p) => p === '/demo' },
    ],
  },
]

function Brand() {
  return (
    <Link
      to="/overview"
      className="flex items-center gap-2 rounded-md text-sm font-semibold tracking-[0.2em] text-graphite focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
    >
      <span className="flex size-7 items-center justify-center rounded-lg bg-primary text-primary-foreground">
        <Route className="size-4" aria-hidden />
      </span>
      TRACE
    </Link>
  )
}

function NavItem({ to, label, icon: Icon, active, onNavigate }: NavEntry & { onNavigate?: () => void }) {
  const { pathname, search } = useLocation()
  const isActive = active(pathname, new URLSearchParams(search).get('tab'))
  return (
    <Link
      to={to}
      onClick={onNavigate}
      aria-current={isActive ? 'page' : undefined}
      className={cn(
          'flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none',
        isActive ? 'bg-sage-light font-medium text-graphite' : 'text-muted-foreground hover:bg-muted hover:text-foreground',
      )}
    >
      <Icon aria-hidden className="size-4 shrink-0" />
      {label}
    </Link>
  )
}

function MainNav({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <nav aria-label="Main" className="flex flex-1 flex-col gap-6 overflow-y-auto">
      {SECTIONS.map((section, i) => (
        <div key={section.title ?? i}>
          {section.title && (
            <p className="mb-1 px-3 text-xs font-medium tracking-wide text-muted-foreground uppercase">{section.title}</p>
          )}
          <ul className="space-y-0.5">
            {section.items.map((item) => (
              <li key={item.to}>
                <NavItem {...item} onNavigate={onNavigate} />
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
        className="inline-flex size-9 items-center justify-center rounded-md hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none lg:hidden"
      >
        <Menu aria-hidden className="size-5" />
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black/40" />
        <Dialog.Content className="fixed inset-y-0 left-0 z-50 flex w-64 flex-col gap-6 border-r border-border bg-card p-4 focus:outline-none">
          <div className="flex items-center justify-between">
            <Brand />
            <Dialog.Close
              aria-label="Close menu"
              className="inline-flex size-8 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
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
function DemoSwitch() {
  const on = useDemoMode()
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      onClick={() => setDemoMode(!on)}
      className="flex items-center gap-2 rounded-full px-2 py-1 text-sm hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
    >
      <span
        aria-hidden
        className={cn(
          'relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors',
          on ? 'bg-primary' : 'bg-border-strong',
        )}
      >
        <span className={cn('size-4 rounded-full bg-card shadow-sm transition-transform', on ? 'translate-x-4.5' : 'translate-x-0.5')} />
      </span>
      {/* text only for screen readers on phones: the header must fit 360 px */}
      <span className="sr-only text-muted-foreground sm:not-sr-only">
        Demo mode <span className="font-medium text-foreground">{on ? 'on' : 'off'}</span>
      </span>
    </button>
  )
}

const today = new Intl.DateTimeFormat('en-GB', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })

function DataBanner() {
  const demo = useDemoMode()
  if (demo) {
    return (
      <div role="status" className="flex shrink-0 items-center justify-center gap-3 bg-warning-soft px-4 py-1.5 text-sm text-warning">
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
      <div role="status" className="shrink-0 bg-warning-soft px-4 py-1.5 text-center text-sm text-warning">
        MOCK MODE — showing labelled fixtures, not engine results.
      </div>
    )
  }
  return null
}

export function AppShell() {
  const { pathname } = useLocation()
  const step = flowStepOf(pathname)
  return (
    <div className="flex h-screen bg-background">
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-card px-3 py-2 text-sm font-medium focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:ring-2 focus:ring-ring"
      >
        Skip to main content
      </a>
      <aside className="hidden w-60 shrink-0 flex-col gap-8 border-r border-border bg-card px-3 py-5 lg:flex">
        <div className="px-3">
          <Brand />
        </div>
        <MainNav />
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-16 shrink-0 items-center gap-4 border-b border-border bg-card px-4 lg:px-6">
          <MobileMenu />
          <span className="lg:hidden">
            <Brand />
          </span>
          <p className="hidden text-sm text-muted-foreground sm:block">{today.format(new Date())}</p>
          <div className="ml-auto flex min-w-0 items-center gap-1 sm:gap-3">
            <DemoSwitch />
            <AccountBadge />
            <Button asChild>
              <Link to="/report">
                <TriangleAlert aria-hidden /> <span className="sr-only sm:not-sr-only">Report incident</span>
              </Link>
            </Button>
          </div>
        </header>
        <DataBanner />
        {step && (
          <div className="shrink-0 overflow-x-auto border-b border-border bg-card px-4 py-2 lg:px-6">
            <Stepper current={step.key} runId={step.runId} />
          </div>
        )}
        <main id="main" tabIndex={-1} className="min-h-0 flex-1 overflow-auto focus:outline-none">
          {DEMO_WORLD_PAGES.test(pathname) && <DemoWorldNotice />}
          <Outlet />
        </main>
      </div>
    </div>
  )
}
