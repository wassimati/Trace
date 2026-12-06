import { useQuery } from '@tanstack/react-query'
import { ArrowRight, Play } from 'lucide-react'
import { Link } from 'react-router'
import { getHealth } from '@/api/client'
import { Button } from '@/ui/primitives/button'
import { useDocumentTitle } from '@/ui/useDocumentTitle'
import { cn } from '@/ui/utils'
import { ChainReaction } from './ChainReaction'
import { WRITE_STATE } from './demo'

/**
 * Home (Aya 1): a welcome page with one sentence and two ways to start, nothing else to read.
 * How TRACE works, why the AI can be trusted and the demo numbers live in the demo (/demo).
 */
export function OverviewPage() {
  useDocumentTitle('Home')
  return (
    <div className="flex min-h-full flex-col">
      <section
        aria-labelledby="hero-h"
        className="mx-auto grid w-full max-w-6xl flex-1 items-center gap-12 px-6 py-16 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]"
      >
        <div>
          <p className="text-sm font-semibold tracking-wider text-recovery uppercase">Welcome to TRACE</p>
          <h1 id="hero-h" className="mt-4 text-4xl leading-tight font-semibold tracking-tight text-balance sm:text-5xl">
            When a truck breaks down, find the best fix in seconds.
          </h1>
          <p className="mt-5 max-w-xl text-lg text-muted-foreground">
            TRACE replays the delivery day, tests every possible fix and shows you the one that costs least, with
            the proof.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Button asChild size="lg">
              <Link to="/demo">
                <Play aria-hidden /> Start the 1-minute demo
              </Link>
            </Button>
            <Button asChild size="lg" variant="outline">
              <Link to="/guided" state={WRITE_STATE}>
                Report a breakdown <ArrowRight aria-hidden />
              </Link>
            </Button>
          </div>
          <p className="mt-4 text-sm text-muted-foreground">New here? Start with the demo: no setup, no account.</p>
        </div>
        <ChainReaction />
      </section>
      <SystemStatus />
    </div>
  )
}

/** One quiet status line from GET /api/health, at the bottom. */
function SystemStatus() {
  const health = useQuery({ queryKey: ['health'], queryFn: getHealth, retry: false })
  return (
    <section aria-label="System status" className="mx-auto w-full max-w-6xl border-t border-border-strong px-6 py-4">
      <p className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-muted-foreground" aria-live="polite">
        <span className="text-xs font-semibold tracking-wider uppercase">System</span>
        {health.isPending && <span>Checking…</span>}
        {health.isError && <StatusDot ok={false} label="Backend unreachable" />}
        {health.isSuccess && (
          <>
            <StatusDot ok={health.data.engine_ready} label={health.data.engine_ready ? 'Engine ready' : 'Engine not ready'} />
            <StatusDot ok={health.data.agents_ready} label={health.data.agents_ready ? 'Agents ready' : 'Agents not ready'} />
            <StatusDot ok={health.data.llm_enabled} label={health.data.llm_enabled ? 'AI on' : 'AI off'} />
            <span className="font-mono text-xs">v{health.data.version}</span>
          </>
        )}
      </p>
    </section>
  )
}

function StatusDot({ ok, label }: { ok: boolean; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span aria-hidden className={cn('size-2 rounded-full', ok ? 'bg-recovery' : 'bg-disruption')} />
      {label}
    </span>
  )
}
