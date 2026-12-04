import { useQueries, useQuery, type UseQueryResult } from '@tanstack/react-query'
import { FlaskConical, MessageCircleQuestion, OctagonAlert } from 'lucide-react'
import type { ReactNode } from 'react'
import { ApiRequestError, getRun } from '@/api/client'
import type { Recommendation, ScenarioDetail, ScenarioMetrics, ScenarioSummary } from '@/api/types'
import { SOURCE_LABEL, formatEur, splitReason } from '@/features/trace/eventDisplay'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/ui/primitives/table'
import { EmptyState, ErrorState, LoadingState } from '@/ui/states'
import { StatusLabel } from '@/ui/status-label'
import { cn } from '@/ui/utils'
import {
  costVsNoAction,
  describeAction,
  describeRunError,
  isUnavailable,
  orderScenarios,
  rankedCount,
  resolveSelected,
  scenarioDetailQuery,
  verdict,
  VERDICT_STATUS,
  type Verdict,
} from './scenarioDisplay'

const METRIC_ROWS: { key: keyof ScenarioMetrics; label: string; eur?: boolean }[] = [
  { key: 'action_cost_eur', label: 'Action cost', eur: true },
  { key: 'penalty_eur', label: 'Penalties', eur: true },
  { key: 'on_time', label: 'On time' },
  { key: 'late', label: 'Late' },
  { key: 'unfulfilled', label: 'Unfulfilled' },
  { key: 'critical_breaches', label: 'Critical breaches' },
  { key: 'hard_violations', label: 'Hard violations' },
]

interface ScenarioLabProps {
  runId: string
  /** Selected scenario id; null selects the recommended one. Selection is local to the workspace. */
  selectedId: string | null
  onSelect: (scenarioId: string) => void
}

/**
 * Scenario Lab (FE-05): the no-action baseline and every candidate side by side, from the run
 * view. Every number comes from the API; the only derived value is the cost difference vs no
 * action. Infeasible plans show their exact reason and no cost, as in the trace.
 */
export function ScenarioLab({ runId, selectedId, onSelect }: ScenarioLabProps) {
  // Same query key as the trace, which refetches it as events arrive.
  const run = useQuery({ queryKey: ['run', runId], queryFn: ({ signal }) => getRun(runId, { signal }), retry: false })
  const scenarios = orderScenarios(run.data)
  const details = useQueries({
    queries: scenarios.map((s) => ({
      ...scenarioDetailQuery(runId, s.scenario_id),
    })),
  })

  if (run.isPending) return <LoadingState label="Loading scenarios…" />
  if (run.isError) return <ErrorState {...describeRunError(run.error)} onRetry={() => void run.refetch()} className="m-3" />

  const view = run.data
  if (view.status === 'FAILED') {
    return (
      <ErrorState
        title="Run failed"
        message={view.error ?? 'The run failed before scenarios could be compared.'}
        className="m-3"
      />
    )
  }
  if (view.status === 'CANCELLED') {
    return <EmptyState icon={OctagonAlert} title="Run cancelled" description="No scenarios were compared." />
  }
  if (view.status === 'NEEDS_CLARIFICATION') {
    return (
      <EmptyState
        icon={MessageCircleQuestion}
        title="Waiting for clarification"
        description="Scenarios are evaluated once the incident is clear."
      />
    )
  }
  if (scenarios.length === 0) {
    return view.status === 'COMPLETED' ? (
      <EmptyState icon={FlaskConical} title="No scenarios were evaluated" description="This run returned no results." />
    ) : (
      <EmptyState icon={FlaskConical} title="Run in progress" description="Scenarios appear once the run reaches ranking." />
    )
  }

  const recommendation = view.recommendation
  const ranked = rankedCount(scenarios)
  const selected = resolveSelected(scenarios, selectedId, recommendation)?.scenario_id

  return (
    <div className="space-y-3 p-3">
      <RecommendationSummary recommendation={recommendation} scenarios={scenarios} baseline={view.baseline} ranked={ranked} />
      {(view.candidates ?? []).length === 0 && (
        <p className="text-sm text-muted-foreground">Only the no-action baseline was evaluated.</p>
      )}
      <Table aria-label="Scenario comparison" className="min-w-[640px]">
        <TableHeader>
          <TableRow>
            <TableHead scope="col" className="w-40">
              <span className="sr-only">Metric</span>
            </TableHead>
            {scenarios.map((s) => (
              <TableHead key={s.scenario_id} scope="col" data-scenario={s.scenario_id} className={cellTone(s, selected)}>
                <button
                  type="button"
                  aria-pressed={s.scenario_id === selected}
                  onClick={() => onSelect(s.scenario_id)}
                  className="w-full rounded-sm py-1 text-left font-medium whitespace-normal text-foreground hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                >
                  {s.label}
                </button>
                <span className="block text-xs font-normal text-muted-foreground">
                  Source: {SOURCE_LABEL[s.source]}
                  {s.origin !== 'ENGINE' && <span className="ml-2 font-mono">{s.origin}</span>}
                </span>
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          <MetricRow label="Verdict" scenarios={scenarios} selected={selected}>
            {(s) => <VerdictCell scenario={s} verdict={verdict(s, recommendation, ranked)} />}
          </MetricRow>
          <MetricRow label="Total cost" scenarios={scenarios} selected={selected}>
            {(s) => (s.feasible ? <span className="font-mono font-semibold">{formatEur(s.metrics.objective_eur)}</span> : <Hidden />)}
          </MetricRow>
          <MetricRow label="vs no action" scenarios={scenarios} selected={selected}>
            {(s) =>
              !s.feasible ? (
                <Hidden />
              ) : s.scenario_id === view.baseline?.scenario_id ? (
                <span className="text-muted-foreground">Reference</span>
              ) : (
                (costVsNoAction(s, view.baseline) ?? <span className="text-muted-foreground">—</span>)
              )
            }
          </MetricRow>
          {METRIC_ROWS.map((row) => (
            <MetricRow key={row.key} label={row.label} scenarios={scenarios} selected={selected}>
              {(s) =>
                s.feasible ? (
                  <span className="font-mono">{row.eur ? formatEur(s.metrics[row.key]) : s.metrics[row.key]}</span>
                ) : (
                  <Hidden />
                )
              }
            </MetricRow>
          ))}
          <MetricRow label="Actions" scenarios={scenarios} selected={selected}>
            {(_, i) => <ActionsCell detail={details[i]} />}
          </MetricRow>
        </TableBody>
      </Table>
    </div>
  )
}

function cellTone(s: ScenarioSummary, selected: string | undefined) {
  return cn('align-top', s.scenario_id === selected && 'bg-accent/60')
}

function MetricRow({
  label,
  scenarios,
  selected,
  children,
}: {
  label: string
  scenarios: ScenarioSummary[]
  selected: string | undefined
  children: (s: ScenarioSummary, index: number) => ReactNode
}) {
  return (
    <TableRow>
      <TableHead scope="row" className="align-top text-muted-foreground">
        {label}
      </TableHead>
      {scenarios.map((s, i) => (
        <TableCell key={s.scenario_id} data-scenario={s.scenario_id} className={cn('whitespace-normal', cellTone(s, selected))}>
          {children(s, i)}
        </TableCell>
      ))}
    </TableRow>
  )
}

/** Metrics of an infeasible plan are not shown: the engine rejected the plan. */
function Hidden() {
  return (
    <span className="text-muted-foreground">
      <span aria-hidden>—</span>
      <span className="sr-only">Not shown for an infeasible plan</span>
    </span>
  )
}

function VerdictCell({ scenario, verdict: v }: { scenario: ScenarioSummary; verdict: Verdict }) {
  const reason = scenario.rejection_reason ? splitReason(scenario.rejection_reason) : undefined
  return (
    <div className="space-y-1">
      <StatusLabel status={VERDICT_STATUS[v.kind]}>{v.label}</StatusLabel>
      {v.rank && <p className="text-xs text-muted-foreground">{v.rank}</p>}
      {v.kind === 'infeasible' && (
        <div className="text-xs">
          {scenario.source === 'LLM' && <p className="text-danger">Proposed by the LLM · rejected by the engine</p>}
          {reason ? (
            <>
              <p>{reason.text}</p>
              {reason.code && <p className="font-mono text-muted-foreground">{reason.code}</p>}
            </>
          ) : (
            <p className="text-muted-foreground">No reason reported.</p>
          )}
        </div>
      )}
    </div>
  )
}

function ActionsCell({ detail }: { detail: UseQueryResult<ScenarioDetail> | undefined }) {
  if (!detail || detail.isPending) return <span className="text-muted-foreground">Loading actions…</span>
  if (detail.isError) {
    if (isUnavailable(detail.error)) return <span className="text-muted-foreground">Actions not available</span>
    const code = detail.error instanceof ApiRequestError ? detail.error.code : undefined
    return (
      <span className="text-muted-foreground">
        Could not load actions{code && <span className="ml-1 font-mono text-xs">{code}</span>}
      </span>
    )
  }
  return (
    <ol className="list-decimal space-y-0.5 pl-4">
      {detail.data.plan.actions.map((a, i) => (
        <li key={i}>{describeAction(a)}</li>
      ))}
    </ol>
  )
}

/** Why the recommended scenario wins, from the Recommendation and its metrics only. */
function RecommendationSummary({
  recommendation,
  scenarios,
  baseline,
  ranked,
}: {
  recommendation: Recommendation | null | undefined
  scenarios: ScenarioSummary[]
  baseline: ScenarioSummary | null | undefined
  ranked: number
}) {
  if (!recommendation) return null
  const winner = scenarios.find((s) => s.scenario_id === recommendation.scenario_id)
  if (!recommendation.scenario_id || !winner) {
    return (
      <div role="note" aria-label="Recommendation" className="rounded-md border border-warning/40 bg-warning-soft p-3 text-sm">
        <p className="font-medium">No feasible recovery plan was found.</p>
        <p className="text-muted-foreground">{recommendation.headline}</p>
      </div>
    )
  }
  const saving = costVsNoAction(winner, baseline)
  return (
    <div
      role="note"
      aria-label="Recommendation"
      className="flex flex-wrap items-start gap-x-6 gap-y-2 rounded-md border border-recovery/40 bg-recovery-soft p-3 text-sm"
    >
      <div className="shrink-0">
        <p className="text-xs font-semibold tracking-wider text-recovery uppercase">Total cost</p>
        <p className="font-mono text-3xl font-semibold">{formatEur(winner.metrics.objective_eur)}</p>
      </div>
      <div className="min-w-0 flex-1">
        <p className="text-xs font-semibold tracking-wider text-recovery uppercase">Recommended · {winner.label}</p>
        <p className="mt-1 font-medium">{recommendation.headline}</p>
        <ul className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-muted-foreground">
          {winner.rank != null && (
            <li>
              Rank {winner.rank} of {ranked} feasible plans · {recommendation.compared_scenarios} scenarios compared
            </li>
          )}
          {saving && <li>{saving}</li>}
          <li>
            {recommendation.goal_achieved
              ? `Goal achieved · ${winner.metrics.critical_breaches} critical breaches`
              : `Goal not achieved: still ${winner.metrics.critical_breaches} critical breaches`}
          </li>
        </ul>
      </div>
    </div>
  )
}
