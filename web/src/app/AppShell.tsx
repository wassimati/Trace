import { Bot, House, LayoutDashboard, Menu, PlayCircle, Route, TriangleAlert, Users, X, type LucideIcon } from 'lucide-react'
import { Dialog } from 'radix-ui'
import { useState } from 'react'
import { NavLink, Outlet } from 'react-router'
import { dataMode } from '@/api/mode'
import { AccountBadge } from '@/features/account/AccountBadge'
import { cn } from '@/ui/utils'

/**
 * Sidebar + top bar. Every page is in the menu: no hidden screens. The demo tour sits apart at
 * the bottom, as a small link. On small screens the menu opens from the top bar.
 */
const NAV: { to: string; label: string; icon: LucideIcon; end?: boolean }[] = [
  { to: '/', label: 'Home', icon: House, end: true },
  { to: '/guided', label: 'Report a breakdown', icon: TriangleAlert },
  { to: '/workspace', label: 'Workspace', icon: LayoutDashboard },
  { to: '/ai', label: 'The AI, honestly', icon: Bot },
  { to: '/account', label: 'Your team', icon: Users },
]
const DEMO = { to: '/demo', label: 'Demo', icon: PlayCircle }

function Brand() {
  return (
    <span className="flex items-center gap-2 text-sm font-semibold tracking-[0.2em] text-on-graphite">
      <Route className="size-4 text-recovery-line" aria-hidden />
      TRACE
    </span>
  )
}

function NavItem({ to, label, icon: Icon, end, small, onNavigate }: (typeof NAV)[number] & { small?: boolean; onNavigate?: () => void }) {
  return (
    <NavLink
      to={to}
      end={end}
      onClick={onNavigate}
      className={({ isActive }) =>
        cn(
          'flex items-center gap-3 rounded-md px-3 transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none',
          small ? 'py-1.5 text-xs' : 'py-2 text-sm',
          isActive
            ? 'bg-graphite-raised font-medium text-on-graphite'
            : 'text-on-graphite-muted hover:bg-graphite-raised hover:text-on-graphite',
        )
      }
    >
      <Icon aria-hidden className={small ? 'size-3.5' : 'size-4'} />
      {label}
    </NavLink>
  )
}

function MainNav({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <nav aria-label="Main" className="flex flex-1 flex-col justify-between gap-6">
      <ul className="space-y-1">
        {NAV.map((item) => (
          <li key={item.to}>
            <NavItem {...item} onNavigate={onNavigate} />
          </li>
        ))}
      </ul>
      <ul>
        <li>
          <NavItem {...DEMO} small onNavigate={onNavigate} />
        </li>
      </ul>
    </nav>
  )
}

function MobileMenu() {
  const [open, setOpen] = useState(false)
  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <Dialog.Trigger
        aria-label="Open menu"
        className="inline-flex size-9 items-center justify-center rounded-md hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none md:hidden"
      >
        <Menu aria-hidden className="size-5" />
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black/40" />
        <Dialog.Content className="fixed inset-y-0 left-0 z-50 flex w-64 flex-col gap-6 bg-graphite p-4 focus:outline-none">
          <div className="flex items-center justify-between">
            <Brand />
            <Dialog.Close
              aria-label="Close menu"
              className="inline-flex size-8 items-center justify-center rounded-md text-on-graphite-muted hover:bg-graphite-raised hover:text-on-graphite"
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

export function AppShell() {
  return (
    <div className="flex h-screen">
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-card px-3 py-2 text-sm font-medium focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:ring-2 focus:ring-ring"
      >
        Skip to main content
      </a>
      <aside className="hidden w-56 shrink-0 flex-col gap-8 bg-graphite px-3 py-4 md:flex">
        <div className="px-3">
          <Brand />
        </div>
        <MainNav />
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-12 shrink-0 items-center gap-3 border-b border-border bg-card px-4">
          <MobileMenu />
          <span className="md:hidden">
            <span className="flex items-center gap-2 text-sm font-semibold tracking-[0.2em]">
              <Route className="size-4 text-primary" aria-hidden />
              TRACE
            </span>
          </span>
          <div className="ml-auto">
            <AccountBadge />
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
    </div>
  )
}
