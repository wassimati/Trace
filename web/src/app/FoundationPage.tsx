import { useQuery } from '@tanstack/react-query'
import { CircleAlert, CircleCheck, LoaderCircle } from 'lucide-react'
import { getHealth } from '@/api/client'
import { dataMode } from '@/api/mode'
import { useDocumentTitle } from '@/ui/useDocumentTitle'

const WORKSTREAMS = [
  { area: 'Overview, incident, trace, scenarios, decision', owner: 'Aya 1', tickets: 'FE-01…FE-06' },
  { area: 'Graph, timeline, inspector, evidence, golden oracle', owner: 'Aya 2', tickets: 'VIS-01…QA-02' },
  { area: 'Agents, recovery search, ranking, benchmark', owner: 'Soultane', tickets: 'AI-01…AI-05, DEC-01' },
  { area: 'Domain, engine, API, persistence, delivery', owner: 'Wassim', tickets: 'SYS-01…SYS-05, OPS-01' },
]

/**
 * Development foundation screen: proves routing, theme, TanStack Query and the /api proxy work.
 * It deliberately shows no simulation results.
 */
export function FoundationPage() {
  useDocumentTitle('Overview')
  const health = useQuery({ queryKey: ['health'], queryFn: getHealth, retry: false })

  return (
    <div className="mx-auto max-w-5xl space-y-8 px-6 py-8">
      <section>
        <h1 className="text-2xl font-semibold tracking-tight">TRACE</h1>
        <p className="mt-1 text-muted-foreground">See the chain reaction. Stop it before it spreads.</p>
        <p className="mt-4 inline-block rounded-md bg-primary-soft px-3 py-1 text-sm text-primary">
          Shared foundation — development in progress
        </p>
      </section>

      <section aria-labelledby="backend-h" className="rounded-lg border bg-card p-5">
        <h2 id="backend-h" className="text-base font-semibold">Backend connection</h2>
        <div className="mt-3 text-sm" aria-live="polite">
          {health.isPending && (
            <p className="flex items-center gap-2 text-muted-foreground">
              <LoaderCircle className="size-4 animate-spin" aria-hidden /> Checking /api/health…
            </p>
          )}
          {health.isError && (
            <p className="flex items-center gap-2 text-danger">
              <CircleAlert className="size-4" aria-hidden /> Backend unreachable — start it with{' '}
              <code className="font-mono">make backend</code>.
            </p>
          )}
          {health.isSuccess && (
            <div className="space-y-2">
              <p className="flex items-center gap-2 text-success">
                <CircleCheck className="size-4" aria-hidden /> Backend reachable
                {dataMode === 'mock' && <span className="text-warning">(mock fixture)</span>}
              </p>
              <dl className="grid grid-cols-2 gap-x-6 gap-y-1 font-mono text-xs sm:grid-cols-4">
                <dt className="text-muted-foreground">version</dt>
                <dd>{health.data.version}</dd>
                <dt className="text-muted-foreground">phase</dt>
                <dd>{health.data.phase}</dd>
                <dt className="text-muted-foreground">llm_enabled</dt>
                <dd>{String(health.data.llm_enabled)}</dd>
                <dt className="text-muted-foreground">engine_ready</dt>
                <dd>{String(health.data.engine_ready)}</dd>
              </dl>
            </div>
          )}
        </div>
      </section>

      <section aria-labelledby="ws-h">
        <h2 id="ws-h" className="text-base font-semibold">Workstreams</h2>
        <table className="mt-3 w-full border-collapse text-left text-sm">
          <thead className="text-muted-foreground">
            <tr className="border-b">
              <th className="py-2 font-medium">Module</th>
              <th className="py-2 font-medium">Owner</th>
              <th className="py-2 font-medium">Tickets</th>
              <th className="py-2 font-medium">Status</th>
            </tr>
          </thead>
          <tbody>
            {WORKSTREAMS.map((w) => (
              <tr key={w.owner} className="border-b last:border-0">
                <td className="py-2">{w.area}</td>
                <td className="py-2">{w.owner}</td>
                <td className="py-2 font-mono text-xs">{w.tickets}</td>
                <td className="py-2 text-muted-foreground">Not started</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  )
}
