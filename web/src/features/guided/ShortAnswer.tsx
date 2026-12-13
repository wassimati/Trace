import { CircleCheck, TriangleAlert, Truck, type LucideIcon } from 'lucide-react'
import type { RunView } from '@/api/types'
import { formatEur } from '@/features/trace/eventDisplay'
import { cn } from '@/ui/utils'
import { breakdownSentence } from './examples'
import type { WorldIndex } from './labels'
import { useRecommendedPlan } from './recommendedPlan'
import { impactOf, tradeOff } from './story'

/**
 * The whole result in three lines, as soon as the run is complete: what happened, what it costs
 * if nobody acts, and TRACE's fix. Every value comes from the run (engine output or labelled
 * fixtures); the next steps hold the details.
 */
export function ShortAnswer({ runId, run, world }: { runId: string; run: RunView; world: WorldIndex | undefined }) {
  const baseline = run.baseline!
  const { recommended, waiting, plan } = useRecommendedPlan(runId, run, world)
  const impact = impactOf(baseline)
  const incident = run.incident
  const saved = recommended ? baseline.metrics.objective_eur - recommended.metrics.objective_eur : 0

  return (
    <section aria-labelledby="short-h" className="overflow-hidden rounded-card border border-recovery bg-card shadow-card">
      <h2 id="short-h" className="border-b border-border bg-recovery-soft px-5 py-3 text-[15px] font-semibold">
        The short answer
      </h2>
      <dl className="divide-y divide-border">
        <Row icon={Truck} tone="text-danger" term="What happened">
          <span data-testid="incident-sentence">
            {incident
              ? breakdownSentence({ truckId: incident.target_vehicle_id, at: incident.at, repairMin: incident.repair_min }, world)
              : 'A truck broke down.'}
          </span>
        </Row>
        <Row icon={TriangleAlert} tone="text-warning" term="If nobody does anything">
          {impact.none ? (
            'Nothing is affected: every shipment still arrives on time.'
          ) : (
            <>
              {tradeOff(baseline.metrics)} Cost: <Eur value={baseline.metrics.objective_eur} />.
            </>
          )}
        </Row>
        {recommended && (
          <Row icon={CircleCheck} tone="text-recovery" term={waiting ? 'TRACE advises' : "TRACE's fix"}>
            {plan}
            {!waiting && (
              <>
                {' '}
                Cost: <Eur value={recommended.metrics.objective_eur} />
                {saved > 0 && (
                  <>
                    , which saves <Eur value={saved} />
                  </>
                )}
                . {tradeOff(recommended.metrics)}
              </>
            )}
          </Row>
        )}
      </dl>
      {recommended && recommended.origin !== 'ENGINE' && (
        <p className="border-t border-border px-5 py-2 text-xs text-muted-foreground">
          {recommended.origin}: illustrative values, not computed by the engine.
        </p>
      )}
    </section>
  )
}

function Row({ icon: Icon, tone, term, children }: { icon: LucideIcon; tone: string; term: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-1 px-5 py-3 sm:grid-cols-[220px_minmax(0,1fr)] sm:gap-4">
      <dt className={cn('flex items-center gap-2 font-semibold', tone)}>
        <Icon className="size-5 shrink-0" aria-hidden /> {term}
      </dt>
      <dd className="text-base">{children}</dd>
    </div>
  )
}

const Eur = ({ value }: { value: number }) => <span className="font-mono font-semibold">{formatEur(value)}</span>
