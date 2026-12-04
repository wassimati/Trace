import { useQuery } from '@tanstack/react-query'
import { FileCheck2 } from 'lucide-react'
import type { ReactNode } from 'react'
import { getRun } from '@/api/client'
import type { Recommendation, ScenarioDetail, ScenarioSummary } from '@/api/types'
import {
  VERDICT_STATUS,
  costVsNoAction,
  describeAction,
  isUnavailable,
  orderScenarios,
  rankedCount,
  resolveSelected,
  scenarioDetailQuery,
  verdict,
} from '@/features/scenarios/scenarioDisplay'
import { SOURCE_LABEL, formatEur, splitReason } from '@/features/trace/eventDisplay'
import { EmptyState, LoadingState } from '@/ui/states'
import { StatusLabel } from '@/ui/status-label'

interface ProofCardProps {
  runId: string
  /** Same selection as the Scenario Lab; null shows the recommended scenario. */
  selectedId: string | null
}

/**
 * Proof card (FE-05): the selected scenario (the recommended one by default) with its ordered
 * actions, evidence ids, constraint check and assumptions. Read-only. Every value comes from
 * the run view and the scenario details; the only derived number is the cost vs no action.
 * Never claims a plan is the best possible one: it is the best of the scenarios compared.
 */
export function ProofCard({ runId, selectedId }: ProofCardProps) {
  // Same query keys as the trace and the Lab: one cache, no extra requests.
  const run = useQuery({ queryKey: ['run', runId], queryFn: ({ signal }) => getRun(runId, { signal }), retry: false })
  const scenarios = orderScenarios(run.data)
  const recommendation = run.data?.recommendation
  const scenario = resolveSelected(scenarios, selectedId, recommendation)
  const detail = useQuery({
    ...scenarioDetailQuery(runId, scenario?.scenario_id ?? ''),
    enabled: scenario !== undefined,
  })

  if (run.isPending) return <LoadingState label="Loading proof card…" />
  if (!scenario) {
    return (
      <EmptyState
        icon={FileCheck2}
        title="No proof card yet"
        description="The proof card appears once the run has ranked its scenarios."
      />
    )
  }

  const v = verdict(scenario, recommendation, rankedCount(scenarios))
  const isRecommended = v.kind === 'recommended'
  const data = detail.data
  const evidence = [...new Set([...(isRecommended ? (recommendation?.evidence_ids ?? []) : []), ...(data?.result.evidence_ids ?? [])])]

  return (
    <article aria-label={`Proof card: ${scenario.label}`} className="space-y-4 p-3 text-sm">
      <header className="space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <StatusLabel status={VERDICT_STATUS[v.kind]}>{v.label}</StatusLabel>
          {v.rank && <span className="text-xs text-muted-foreground">{v.rank}</span>}
        </div>
        <h3 className="font-semibold">{scenario.label}</h3>
        <p className="text-xs text-muted-foreground">
          Source: {SOURCE_LABEL[scenario.source]}
          {scenario.origin !== 'ENGINE' && <span className="ml-2 font-mono">{scenario.origin}</span>}
        </p>
      </header>

      {isRecommended && recommendation && <p className="font-medium">{recommendation.headline}</p>}

      <Outcome scenario={scenario} baseline={run.data?.baseline} recommendation={isRecommended ? (recommendation ?? undefined) : undefined} />

      <Section title="Actions, in order">
        <DetailState detail={detail}>
          {(d) => (
            <>
              <ol className="list-decimal space-y-0.5 pl-4">
                {d.plan.actions.map((a, i) => (
                  <li key={i}>{describeAction(a)}</li>
                ))}
              </ol>
              {d.plan.rationale && (
                <p className="mt-2 text-xs text-muted-foreground">
                  <span className="font-medium">Proposer&apos;s rationale:</span> {d.plan.rationale}
                </p>
              )}
            </>
          )}
        </DetailState>
      </Section>

      <Section title="Constraints">
        <Constraints scenario={scenario} detail={data} />
      </Section>

      <Section title="Evidence">
        {evidence.length > 0 ? (
          <ul aria-label="Evidence ids" className="flex flex-wrap gap-1.5">
            {evidence.map((id) => (
              <li key={id} className="rounded-sm bg-muted px-1.5 py-0.5 font-mono text-xs">
                {id}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-muted-foreground">
            {detail.isPending ? 'Loading evidence…' : 'No evidence ids available for this scenario.'}
          </p>
        )}
      </Section>

      {isRecommended && recommendation && recommendation.assumptions.length > 0 && (
        <Section title="Assumptions">
          <ul className="list-disc space-y-0.5 pl-4">
            {recommendation.assumptions.map((a) => (
              <li key={a}>{a}</li>
            ))}
          </ul>
        </Section>
      )}

      {isRecommended && recommendation && (
        <p className="border-t pt-3 text-xs text-muted-foreground">
          Best of the {recommendation.compared_scenarios} scenarios compared by the engine, not proven best overall.
        </p>
      )}
    </article>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h4 className="mb-1 text-xs font-medium tracking-wide text-muted-foreground uppercase">{title}</h4>
      {children}
    </section>
  )
}

function Outcome({
  scenario,
  baseline,
  recommendation,
}: {
  scenario: ScenarioSummary
  baseline: ScenarioSummary | null | undefined
  recommendation: Recommendation | undefined
}) {
  if (!scenario.feasible) {
    const reason = scenario.rejection_reason ? splitReason(scenario.rejection_reason) : undefined
    return (
      <div role="note" className="space-y-1 rounded-md border border-danger/30 bg-danger-soft p-3">
        <p className="text-xs font-medium text-danger">
          {scenario.source === 'LLM' ? 'Proposed by the LLM · rejected by the engine' : 'Rejected by the engine'}
        </p>
        <p>{reason?.text ?? 'No reason reported.'}</p>
        {reason?.code && <p className="font-mono text-xs text-muted-foreground">{reason.code}</p>}
      </div>
    )
  }
  const vs = costVsNoAction(scenario, baseline)
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
      <dt className="text-muted-foreground">Total cost</dt>
      <dd className="font-mono text-2xl font-semibold">{formatEur(scenario.metrics.objective_eur)}</dd>
      {vs && (
        <>
          <dt className="text-muted-foreground">vs no action</dt>
          <dd>{vs}</dd>
        </>
      )}
      <dt className="text-muted-foreground">Critical breaches</dt>
      <dd className="font-mono">{scenario.metrics.critical_breaches}</dd>
      {recommendation && (
        <>
          <dt className="text-muted-foreground">Goal</dt>
          <dd>{recommendation.goal_achieved ? 'Achieved' : 'Not achieved'}</dd>
        </>
      )}
    </dl>
  )
}

function Constraints({ scenario, detail }: { scenario: ScenarioSummary; detail: ScenarioDetail | undefined }) {
  const violations = detail?.result.violations ?? []
  if (violations.length > 0) {
    return (
      <ul className="space-y-1">
        {violations.map((v, i) => (
          <li key={i}>
            <span className="font-mono text-xs">{v.code}</span>
            {v.action_index != null && <span className="text-muted-foreground"> · action {v.action_index + 1}</span>}
            <span>: {v.message}</span>
          </li>
        ))}
      </ul>
    )
  }
  if (!scenario.feasible) return <p className="text-muted-foreground">Violation details not available; see the reason above.</p>
  return <p>{scenario.metrics.hard_violations} hard constraint violations.</p>
}

function DetailState({
  detail,
  children,
}: {
  detail: { isPending: boolean; isError: boolean; error: unknown; data?: ScenarioDetail }
  children: (d: ScenarioDetail) => ReactNode
}) {
  if (detail.data) return <>{children(detail.data)}</>
  if (detail.isError) {
    return <p className="text-muted-foreground">{isUnavailable(detail.error) ? 'Actions not available' : 'Could not load actions.'}</p>
  }
  return <p className="text-muted-foreground">Loading actions…</p>
}
