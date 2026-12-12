import { OriginBadge } from '@/features/graph/OriginBadge'
import { cn } from '@/ui/utils'
import { columnBest, eur, PARAMETER_LABEL, planLabel, showsNumbers, type RobustnessReport } from './resilience'

/**
 * Robustness grid (RES-05): the same plans re-checked by the engine for several incident
 * durations. Bold = cheapest plan in that column. The safest choice when the duration is
 * unknown is the plan whose worst gap to the column's best (max regret) is smallest.
 */
export function RobustnessView({ report }: { report: RobustnessReport }) {
  const numbers = showsNumbers(report)
  const best = columnBest(report)
  const param = PARAMETER_LABEL[report.parameter] ?? report.parameter
  return (
    <section aria-labelledby="robust-grid" className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="robust-grid" className="text-[15px] leading-6 font-semibold">
          What if it lasts longer or shorter?
        </h2>
        <OriginBadge origin={report.provenance.origin} />
      </div>
      {!numbers ? (
        <p role="alert" className="rounded-lg border border-warning/30 bg-warning-soft px-3 py-2 text-[13px] text-warning">
          This report is not an engine result, so its figures are not shown.
        </p>
      ) : (
        <div className="relative overflow-x-auto">
          <table className="w-full text-[13px]">
            <caption className="mb-2 text-left text-[12px] text-muted-foreground">
              Cost of the day per plan, for each {param.toLowerCase()} (minutes). ★ = cheapest in that column.
            </caption>
            <thead>
              <tr className="bg-surface-2 text-left text-[12px] text-muted-foreground">
                <th scope="col" className="rounded-l-md px-3 py-2 font-medium">Plan</th>
                {report.grid_values.map((g) => (
                  <th key={g} scope="col" className="px-3 py-2 text-right font-medium">
                    {g} min
                  </th>
                ))}
                <th scope="col" className="rounded-r-md px-3 py-2 text-right font-medium">Worst gap</th>
              </tr>
            </thead>
            <tbody>
              {report.rows.map((r, i) => {
                const safest = r.plan_id === report.minimax_regret_plan_id
                return (
                  <tr
                    key={r.plan_id}
                    data-testid="robust-row"
                    className={cn('border-b border-border last:border-0', safest && 'bg-primary-soft')}
                  >
                    <th scope="row" className="px-3 py-2 text-left font-medium" title={r.plan_id}>
                      {planLabel(r.plan_id)}
                      {safest && <span className="ml-2 rounded-full bg-card px-1.5 py-0.5 text-[11px] text-primary">safest if unsure</span>}
                    </th>
                    {r.costs.map((c, col) => (
                      <td key={col} className={cn('figure px-3 py-2 text-right', best[col] === i && 'font-semibold')}>
                        {eur(c)}
                        {/* RES-05 review: not by weight alone */}
                        {best[col] === i && (
                          <>
                            <span aria-hidden="true" className="ml-1 text-xs text-primary">
                              ★
                            </span>
                            <span className="sr-only"> (cheapest for this duration)</span>
                          </>
                        )}
                      </td>
                    ))}
                    <td className="figure px-3 py-2 text-right">{eur(r.max_regret)}</td>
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
