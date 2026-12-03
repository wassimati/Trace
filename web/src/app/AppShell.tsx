import { Outlet } from 'react-router'
import { dataMode } from '@/api/mode'

/** Minimal shell. Owner: Aya 1 (FE-01) replaces this with the real navigation and layout. */
export function AppShell() {
  return (
    <div className="min-h-screen">
      <header className="border-b bg-card">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-6 py-3">
          <span className="font-semibold tracking-[0.2em]">TRACE</span>
          <span className="text-sm text-muted-foreground">The Semicolons</span>
        </div>
      </header>
      {dataMode === 'mock' && (
        <div role="status" className="bg-warning-soft px-6 py-2 text-center text-sm text-warning">
          MOCK MODE — showing labelled fixtures, not engine results.
        </div>
      )}
      <main className="mx-auto max-w-5xl px-6 py-8">
        <Outlet />
      </main>
    </div>
  )
}
