import { useQuery } from '@tanstack/react-query'
import { ArrowRight, CircleCheck, FileCheck2, Lightbulb } from 'lucide-react'
import type { RunView, ScenarioMetrics } from '@/api/types'
import { ProofCard } from '@/features/decision/ProofCard'
import { scenarioDetailQuery } from '@/features/scenarios/scenarioDisplay'
import { formatEur } from '@/features/trace/eventDisplay'
import { labelIdsIn, type WorldIndex } from './labels'
import { impactOf, planLabel, planSentence, waitingSentences, whySentences } from './story'

const ROWS: { label: string; value: (m: ScenarioMetrics) => string }[] = [
  { label: 'Cost', value: (m) => formatEur(m.objective_eur) },
  { label: 'Shipments not delivered', value: (m) => String(m.unfulfilled) },
  { label: 'Shipments late', value: (m) => String(m.late) },
  { label: 'Critical shipments affected', value: (m) => String(m.critical_breaches) },
]

/** Step 4: the engine's recommendation, why it works, and the difference it makes. */
export function StepRecommendation({ runId, run, world }: { runId: string; run: RunView; world: WorldIndex | undefined }) {
  const baseline = run.baseline!
  const recommended = run.candidates.find((s) => s.scenario_id === run.recommendation?.scenario_id) ??
    (run.recommendation?.scenario_id === baseline.scenario_id ? baseline : undefined)
  const detail = useQuery({ ...scenarioDetailQuery(runId, recommended?.scenario_id ?? ''), enabled: recommended !== undefined })
  if (!recommended) return <p className="text-muted-foreground">The engine did not recommend a plan for this run.</p>

  const waiting = recommended.scenario_id === baseline.scenario_id
  const impact = impactOf(baseline)
  const plan = waiting
    ? impact.none
      ? 'Nothing is affected, so no change is needed.'
      : 'Wait for the repair: every fix costs more than the delay.'
    : (planSentence(detail.data?.plan?.actions, world) ?? `${labelIdsIn(planLabel(recommended), world)}.`)
  const why = waiting ? waitingSentences(run, detail.data, world) : whySentences(recommended, detail.data, baseline, world)

  return (
    <div className="space-y-6">
      <section aria-labelledby="rec-h" className="rounded-md border-2 border-recovery bg-recovery-soft p-5">
        <h2 id="rec-h" className="flex items-center gap-2 text-sm font-semibold text-recovery">
          <CircleCheck className="size-5" aria-hidden /> TRACE recommends
        </h2>
        <p className="mt-2 text-xl font-medium">{plan}</p>
        {!waiting && (
          <p className="mt-4 flex flex-wrap items-center gap-3 font-mono text-4xl font-semibold" aria-label={`Cost goes from ${formatEur(baseline.metrics.objective_eur)} to ${formatEur(recommended.metrics.objective_eur)}`}>
            <span className="text-danger line-through decoration-2">{formatEur(baseline.metrics.objective_eur)}</span>
            <ArrowRight className="size-7 text-muted-foreground" aria-hidden />
            <span>{formatEur(recommended.metrics.objective_eur)}</span>
          </p>
        )}
        {recommended.origin !== 'ENGINE' && (
          <p className="mt-2 text-xs text-muted-foreground">
            <span className="mr-1 rounded-sm bg-card px-1 font-mono">{recommended.origin}</span>
            Not computed by the engine: illustrative values.
          </p>
        )}
      </section>

      {why.length > 0 && (
        <section aria-labelledby="why-h" className="rounded-md border border-border-strong bg-card p-5">
          <h2 id="why-h" className="flex items-center gap-2 font-semibold">
            <Lightbulb className="size-5 text-muted-foreground" aria-hidden /> Why this plan?
          </h2>
          <ul className="mt-3 space-y-2">
            {why.map((s) => (
              <li key={s} className="flex gap-2">
                <CircleCheck className="mt-0.5 size-4 shrink-0 text-recovery" aria-hidden />
                <span>{s}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section aria-labelledby="compare-h">
        <h2 id="compare-h" className="mb-2 font-semibold">
          Without TRACE / With TRACE
        </h2>
        <table className="w-full overflow-hidden rounded-md border border-border-strong bg-card text-left">
          <thead className="bg-panel-header text-sm">
            <tr>
              <th scope="col" className="px-4 py-2 font-medium">
                <span className="sr-only">Measure</span>
              </th>
              <th scope="col" className="px-4 py-2 font-medium">Without TRACE (do nothing)</th>
              <th scope="col" className="px-4 py-2 font-medium">With TRACE</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {ROWS.map((row) => (
              <tr key={row.label}>
                <th scope="row" className="px-4 py-2 text-sm font-normal text-muted-foreground">
                  {row.label}
                </th>
                <td className="px-4 py-2 font-mono text-lg">{row.value(baseline.metrics)}</td>
                <td className="px-4 py-2 font-mono text-lg font-semibold text-recovery">{row.value(recommended.metrics)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <details className="rounded-md border border-border-strong bg-card">
        <summary className="flex cursor-pointer items-center gap-2 px-4 py-3 font-medium focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
          <FileCheck2 className="size-4 text-muted-foreground" aria-hidden /> Show the full proof card
        </summary>
        <div className="border-t border-border-strong">
          <ProofCard runId={runId} selectedId={null} />
        </div>
      </details>
    </div>
  )
}
