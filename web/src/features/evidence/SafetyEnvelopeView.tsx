import { OriginBadge } from '@/features/graph/OriginBadge'
import type { ConnectionEnvelope, SafetyEnvelope } from '@/api/v2'
import { cn } from '@/ui/utils'
import { eur, planLabel, showsNumbers } from './resilience'
import { margin } from './envelope'

const STATUS: Record<ConnectionEnvelope['status'], { label: string; className: string }> = {
  THRESHOLD: { label: 'Exact', className: 'text-foreground' },
  LOWER_BOUND: { label: 'At least', className: 'text-success' },
  NON_MONOTONE: { label: 'Unstable', className: 'text-warning' },
  UNAVAILABLE: { label: 'Not checked', className: 'text-muted-foreground' },
}

const BREAK_LABEL: Record<string, string> = {
  HARD_CONSTRAINT: 'the plan stops being workable',
  TRANSFER_CUTOFF: 'goods miss this transfer',
  DEADLINE: 'a delivery arrives later',
  COST: 'the cost goes up',
}


/**
 * Safety envelope (RES-03): for each transfer the plan relies on, how many minutes the inbound
 * trip may run late before the plan's outcome changes. Numbers only from engine results.
 */
export function SafetyEnvelopeView({ envelope }: { envelope: SafetyEnvelope }) {
  const numbers = showsNumbers(envelope)
  const rows = [...envelope.connections].sort(
    (a, b) => (a.absorbable_delay_min ?? Number.MAX_SAFE_INTEGER) - (b.absorbable_delay_min ?? Number.MAX_SAFE_INTEGER),
  )
  return (
    <section aria-labelledby="envelope-h" className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="envelope-h" className="text-[15px] leading-6 font-semibold">
          Safety margins{envelope.plan_id ? ` of ${planLabel(envelope.plan_id)}` : ''}
        </h2>
        <OriginBadge origin={envelope.provenance.origin} />
      </div>
      {!numbers ? (
        <p role="alert" className="rounded-lg border border-warning/30 bg-warning-soft px-3 py-2 text-[13px] text-warning">
          This report is not an engine result, so its figures are not shown.
        </p>
      ) : rows.length === 0 ? (
        <p className="text-[13px] text-muted-foreground">This plan has no transfers between trips, so there is nothing to protect.</p>
      ) : (
        <div className="relative overflow-x-auto">
          <table className="w-full text-[13px]">
            <caption className="mb-2 text-left text-[12px] text-muted-foreground">
              How many minutes the incoming trip of each transfer may run late before the whole plan's outcome (cost, deliveries or workability) changes. Smallest margin first.
            </caption>
            <thead>
              <tr className="bg-surface-2 text-left text-[12px] text-muted-foreground">
                <th scope="col" className="rounded-l-md px-3 py-2 font-medium">Transfer</th>
                <th scope="col" className="px-3 py-2 text-right font-medium">Margin</th>
                <th scope="col" className="px-3 py-2 font-medium">Result</th>
                <th scope="col" className="rounded-r-md px-3 py-2 font-medium">What changes first</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => {
                const s = STATUS[c.status]
                return (
                  <tr key={`${c.source_leg_id}-${c.target_leg_id}`} data-testid="envelope-row" className="border-b border-border align-top last:border-0">
                    <th scope="row" className="px-3 py-2 text-left font-medium">
                      {c.source_leg_id} → {c.target_leg_id}
                    </th>
                    <td className="figure px-3 py-2 text-right font-mono">{margin(c)}</td>
                    <td className={cn('px-3 py-2', s.className)}>{s.label}</td>
                    <td className="px-3 py-2 text-muted-foreground">
                      {c.status === 'THRESHOLD' && c.first_changed
                        ? `At ${c.first_changed.delay_min} min ${BREAK_LABEL[c.binding_constraint ?? ''] ?? (c.binding_constraint ?? 'the outcome changes')} (${eur(c.first_changed.objective)})`
                        : c.status === 'LOWER_BOUND'
                          ? `Nothing changes up to the ${c.tested_max_delay_min ?? ''} min tested`
                          : c.status === 'NON_MONOTONE'
                            ? c.grid.map((p) => `${p.delay_min} min: ${eur(p.objective)}${p.feasible ? '' : ' (not workable)'}`).join(' · ')
                            : (c.reason ?? 'not checked')}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
