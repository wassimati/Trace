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
        <h2 id="robust-grid" className="text-lg font-semibold">
          What if it lasts longer or shorter?
        </h2>
        <OriginBadge origin={report.provenance.origin} />
      </div>
      {!numbers ? (
        <p role="alert" className="rounded border border-warning bg-warning-soft p-3 text-sm text-warning">
          This report is not an engine result, so its figures are not shown.
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <caption className="mb-2 text-left text-muted-foreground">
              Cost of the day per plan, for each {param.toLowerCase()} (minutes). ★ = cheapest in that column.
            </caption>
            <thead>
              <tr className="border-b border-border text-left">
                <th scope="col" className="py-1 pr-3">Plan</th>
                {report.grid_values.map((g) => (
                  <th key={g} scope="col" className="py-1 pr-3 text-right">
                    {g} min
                  </th>
                ))}
                <th scope="col" className="py-1 text-right">Worst gap</th>
              </tr>
            </thead>
            <tbody>
              {report.rows.map((r, i) => {
                const safest = r.plan_id === report.minimax_regret_plan_id
                return (
                  <tr
                    key={r.plan_id}
                    data-testid="robust-row"
                    className={cn('border-b border-border', safest && 'bg-recovery-soft')}
                  >
                    <th scope="row" className="py-1 pr-3 text-left font-medium" title={r.plan_id}>
                      {planLabel(r.plan_id)}
                      {safest && <span className="ml-2 text-xs text-primary">safest if unsure</span>}
                    </th>
                    {r.costs.map((c, col) => (
                      <td key={col} className={cn('py-1 pr-3 text-right', best[col] === i && 'font-bold')}>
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
                    <td className="py-1 text-right">{eur(r.max_regret)}</td>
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
