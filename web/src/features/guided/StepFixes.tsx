import { useQueries } from '@tanstack/react-query'
import { Ban, CircleCheck, Hourglass, Lightbulb, Scale, Wrench, Zap, type LucideIcon } from 'lucide-react'
import { Suspense, lazy } from 'react'
import type { RunView, ScenarioDetail, ScenarioSummary } from '@/api/types'
import { scenarioDetailQuery } from '@/features/scenarios/scenarioDisplay'
import { formatEur } from '@/features/trace/eventDisplay'
import { LoadingState } from '@/ui/states'
import { cn } from '@/ui/utils'
import { EntityTag } from './EntityTag'
import { labelIdsIn, type WorldIndex } from './labels'
import { cardLine, checkedIdeas, fixCards, impactOf, planLabel, planSentence, rejections, tradeOff, type FixRole } from './story'

// Aya 2's comparison brings React Flow: load it on demand, like the other graph screens.
const QuickFixVsTrace = lazy(() =>
  import('@/features/graph/QuickFixVsTrace').then((m) => ({ default: m.QuickFixVsTrace })),
)

const ROLE_ICON: Record<FixRole, LucideIcon> = { nothing: Hourglass, quick: Zap, trace: Wrench }

/** The plan in words from its details; without details, the engine's label with ids labelled. */
function describePlan(s: ScenarioSummary, detail: ScenarioDetail | undefined, w: WorldIndex | undefined): string {
  return planSentence(detail?.plan?.actions, w) ?? `${labelIdsIn(planLabel(s), w)}.`
}

/** Step 3: the fixes side by side, then any plan the engine refused and why. */
export function StepFixes({ runId, run, world }: { runId: string; run: RunView; world: WorldIndex | undefined }) {
  const impact = impactOf(run.baseline!)
  const cards = fixCards(run)
  const refused = rejections(run)
  const checked = checkedIdeas(run, cards)
  const details = useQueries({
    queries: [...cards.map((c) => c.scenario), ...checked.map((c) => c.scenario), ...refused.map((r) => r.scenario)].map((s) =>
      scenarioDetailQuery(runId, s.scenario_id),
    ),
  })
  const detailOf = (s: ScenarioSummary) => details.find((d) => d.data?.summary.scenario_id === s.scenario_id)?.data

  return (
    <div className="space-y-8">
      <ul aria-label="Possible fixes" className={cn('grid gap-4', cards.length === 3 ? 'lg:grid-cols-3' : 'md:grid-cols-2')}>
        {cards.map((card) => {
          const Icon = ROLE_ICON[card.role]
          const plan = card.role === 'nothing' ? undefined : describePlan(card.scenario, detailOf(card.scenario), world)
          return (
            <li
              key={card.role}
              aria-label={`${card.title}${card.recommended ? ', recommended' : ''}`}
              className={cn(
                'flex flex-col gap-3 rounded-lg border bg-card p-4',
                card.recommended ? 'border border-recovery shadow-card bg-recovery-soft' : 'border-border',
              )}
            >
              <div className="flex items-center justify-between gap-2">
                <h2 className="flex items-center gap-2 font-semibold">
                  <Icon className="size-5 text-muted-foreground" aria-hidden /> {card.title}
                </h2>
                {card.recommended && (
                  <span className="inline-flex items-center gap-1 rounded-full bg-recovery px-2 py-0.5 text-xs font-semibold text-primary-foreground">
                    <CircleCheck className="size-3.5" aria-hidden /> Recommended
                  </span>
                )}
              </div>
              <p className="font-mono text-4xl font-semibold">{formatEur(card.scenario.metrics.objective_eur)}</p>
              {plan && <p className="text-[13px]">{plan}</p>}
              <p className={cn('text-[13px] font-medium', card.recommended && 'text-recovery')}>{cardLine(card, run, impact)}</p>
              {card.sameAsSearch && (
                <p className="text-[13px] text-muted-foreground">TRACE&apos;s search found the same fix.</p>
              )}
              <p className="mt-auto border-t border-border pt-2 text-[13px] text-muted-foreground">{tradeOff(card.scenario.metrics)}</p>
            </li>
          )
        })}
      </ul>
      {/* Aya 2: the quick fix and TRACE's plan replayed side by side on one clock. */}
      <Suspense fallback={<LoadingState label="Loading the two futures…" />}>
        <QuickFixVsTrace runId={runId} />
      </Suspense>

      {checked.length > 0 && (
        <section aria-labelledby="checked-h" className="space-y-3">
          <h2 id="checked-h" className="text-[13px] font-semibold">
            Ideas the engine checked but did not pick
          </h2>
          {checked.map((c) => (
            <article key={c.scenario.scenario_id} className="rounded-card border border-border bg-card p-4 shadow-card">
              <p className="flex items-start gap-2">
                <Lightbulb className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
                <span>
                  <span className="font-semibold">{c.who} suggested:</span>{' '}
                  {describePlan(c.scenario, detailOf(c.scenario), world)}
                  {c.scenario.origin !== 'ENGINE' && (
                    <span className="ml-2 rounded-sm bg-muted px-1 font-mono text-xs">{c.scenario.origin}</span>
                  )}
                </span>
              </p>
              <p className="mt-2 flex items-start gap-2 font-medium">
                <Scale className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
                <span>{c.verdict}</span>
              </p>
              <p className="mt-1 pl-6 text-[13px] text-muted-foreground">{tradeOff(c.scenario.metrics)}</p>
            </article>
          ))}
        </section>
      )}

      {refused.length > 0 && (
        <section aria-labelledby="refused-h" className="space-y-3">
          <h2 id="refused-h" className="text-[13px] font-semibold">
            Ideas the engine threw out
          </h2>
          {refused.map((r) => (
            <article key={r.scenario.scenario_id} className="rounded-lg border border-danger/40 bg-danger-soft p-4">
              <p className="flex items-start gap-2">
                <Lightbulb className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
                <span>
                  <span className="font-semibold">{r.who} suggested:</span>{' '}
                  {describePlan(r.scenario, detailOf(r.scenario), world)}
                  {r.scenario.origin !== 'ENGINE' && (
                    <span className="ml-2 rounded-sm bg-card px-1 font-mono text-xs">{r.scenario.origin}</span>
                  )}
                </span>
              </p>
              <p className="mt-2 flex items-start gap-2 font-medium text-danger">
                <Ban className="mt-0.5 size-4 shrink-0" aria-hidden />
                <span>
                  The engine rejected it because {r.because}.
                </span>
              </p>
              {r.entityIds.length > 0 && (
                <ul aria-label="Involved" className="mt-3 flex flex-wrap gap-4 text-[13px]">
                  {r.entityIds.map((id) => (
                    <li key={id}>
                      <EntityTag id={id} world={world} />
                    </li>
                  ))}
                </ul>
              )}
            </article>
          ))}
        </section>
      )}
    </div>
  )
}
