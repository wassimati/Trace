import {
  Bot,
  LayoutDashboard,
  Menu,
  Package,
  PlayCircle,
  Route,
  ShieldCheck,
  SquareStack,
  TriangleAlert,
  Truck,
  Users,
  Warehouse,
  Waypoints,
  X,
  type LucideIcon,
} from 'lucide-react'
import { Dialog } from 'radix-ui'
import { useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router'
import { setDemoMode, useDemoMode } from '@/api/demoMode'
import { getDataMode } from '@/api/mode'
import { AccountBadge } from '@/features/account/AccountBadge'
import { Button } from '@/ui/primitives/button'
import { cn } from '@/ui/utils'
import { flowStepOf } from './flow'
import { Stepper } from './Stepper'

/**
 * App shell (Aya 1, UI rebuild): white sidebar, top bar with the date, the demo-mode switch and
 * the one primary action ("Report incident"), and the incident stepper while a step of the
 * flow is open. Every page is in the menu: no hidden screens.
 */
type NavEntry = { to: string; label: string; icon: LucideIcon; end?: boolean }

const SECTIONS: { title?: string; items: NavEntry[] }[] = [
  {
    items: [
      { to: '/overview', label: 'Overview', icon: LayoutDashboard, end: true },
      { to: '/report', label: 'Report incident', icon: TriangleAlert },
      { to: '/impact', label: 'Impact', icon: Waypoints },
      { to: '/plans', label: 'Plans', icon: SquareStack },
      { to: '/proof', label: 'Proof', icon: ShieldCheck },
    ],
  },
  {
    title: 'Network',
    items: [
      { to: '/fleet', label: 'Fleet', icon: Truck },
      { to: '/shipments', label: 'Shipments', icon: Package },
      { to: '/hubs', label: 'Hubs', icon: Warehouse },
    ],
  },
  {
    title: 'More',
    items: [
      { to: '/ai', label: 'The AI, honestly', icon: Bot },
      { to: '/account', label: 'Your team', icon: Users },
      { to: '/demo', label: '1-minute demo', icon: PlayCircle },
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

function NavItem({ to, label, icon: Icon, end, onNavigate }: NavEntry & { onNavigate?: () => void }) {
  return (
    <NavLink
      to={to}
      end={end}
      onClick={onNavigate}
      className={({ isActive }) =>
        cn(
          'flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none',
          isActive ? 'bg-sage-light font-medium text-graphite' : 'text-muted-foreground hover:bg-muted hover:text-foreground',
        )
      }
    >
      <Icon aria-hidden className="size-4 shrink-0" />
      {label}
    </NavLink>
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
          <Outlet />
        </main>
      </div>
    </div>
  )
}
