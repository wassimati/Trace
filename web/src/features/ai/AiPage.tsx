import { useQuery } from '@tanstack/react-query'
import { Ban, CircleCheck, CircleX, Cpu, Gauge, Info, ShieldCheck, Sparkles } from 'lucide-react'
import { Link, useParams } from 'react-router'
import { ApiRequestError, getLatestBenchmark, getRun } from '@/api/client'
import type { BenchmarkReport, RunView, ScenarioSummary } from '@/api/types'
import { labelIdsIn, useWorld, type WorldIndex } from '@/features/guided/labels'
import { planLabel, rejections } from '@/features/guided/story'
import { formatEur } from '@/features/trace/eventDisplay'
import { Page, PageHeader } from '@/ui/page-header'
import { LoadingState } from '@/ui/states'
import { useDocumentTitle } from '@/ui/useDocumentTitle'
import { cn } from '@/ui/utils'
import { APPROACHES, aiSentence, caseRows, compare, hasAi, intakeSummary, type CaseRow, type Cell } from './benchmark'

/**
 * The honest AI page (TEN-09, Aya 1): what the AI did in one run, and how its ideas compare with
 * TRACE's search on the latest real benchmark. Numbers come only from the API (benchmark origin
 * ENGINE, the run's own results); every sentence is counted from them, never written ahead.
 */
export function AiPage() {
  const { runId } = useParams()
  useDocumentTitle('AI transparency')
  const { index: world } = useWorld()
  return (
    <Page>
      <PageHeader
        title="AI transparency"
        lead="TRACE can ask an AI (Google Gemini, free tier) for fix ideas. The AI never decides: the simulation engine checks every idea, and only what works can be recommended. Here is what the AI really contributes."
      />
      <div className="grid gap-4 md:grid-cols-3">
        <Principle icon={Sparkles} title="What the AI does">
          Reads a written incident report into a form you check, and suggests fix ideas. Every idea is a typed plan,
          never code.
        </Principle>
        <Principle icon={Ban} title="What it never does">
          It does not approve, rank or price plans. The deterministic engine simulates every idea; a plan that breaks a
          rule is thrown out, whoever proposed it.
        </Principle>
        <Principle icon={Gauge} title="Limits">
          Free tier only, with a capped number of calls. When the AI is off or the cap is reached, TRACE carries on with
          its own rules and search, and says so.
        </Principle>
      </div>
      {runId && <InThisRun runId={runId} world={world} />}
      <Benchmark />
    </Page>
  )
}

function Principle({ icon: Icon, title, children }: { icon: typeof Cpu; title: string; children: React.ReactNode }) {
  return (
    <div className="rounded-card border border-border bg-card p-5 shadow-card">
      <h2 className="flex items-center gap-2.5 text-[15px] font-semibold">
        <span aria-hidden className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary-soft text-primary">
          <Icon className="size-4" />
        </span>
        {title}
      </h2>
      <p className="mt-2 text-[13px] text-muted-foreground">{children}</p>
    </div>
  )
}

// ------------------------------------------------------------------------------- this run

function InThisRun({ runId, world }: { runId: string; world: WorldIndex | undefined }) {
  const run = useQuery({ queryKey: ['run', runId], queryFn: ({ signal }) => getRun(runId, { signal }), retry: false })
  return (
    <section aria-labelledby="run-h" className="rounded-card border border-border bg-card shadow-card">
      <h2 id="run-h" className="px-5 pt-4 text-[15px] font-semibold">
        What the AI did in your run
      </h2>
      <div className="space-y-4 p-5 pt-3 text-[13px]">
        {run.isPending && <LoadingState label="Reading your run…" />}
        {run.isError && <p className="text-muted-foreground">This run could not be read, so there is nothing to show for it.</p>}
        {run.data && <RunStory run={run.data} world={world} />}
        <Link to={`/guided/${encodeURIComponent(runId)}/happened`} className="inline-block text-sm font-medium text-primary hover:underline">
          Back to your run
        </Link>
      </div>
    </section>
  )
}

function RunStory({ run, world }: { run: RunView; world: WorldIndex | undefined }) {
  if (run.mode === 'DETERMINISTIC') {
    return <p>You did not ask the AI for ideas in this run. Every plan came from TRACE's own rules and search.</p>
  }
  if (run.llm_degraded) {
    return (
      <p>
        You asked the AI for ideas, but it was not available (for example, the free daily limit was reached). TRACE
        carried on with its own rules and search, so the result does not depend on it.
      </p>
    )
  }
  if (run.status !== 'COMPLETED') return <p className="text-muted-foreground">The run is not finished yet.</p>

  const ai = run.candidates.filter((s) => s.source === 'LLM')
  const rejected = new Map(rejections(run).map((r) => [r.scenario.scenario_id, r]))
  const winner = run.candidates.find((s) => s.scenario_id === run.recommendation?.scenario_id)
  const calls = run.usage?.llm_calls ?? 0
  return (
    <>
      <p>
        {calls > 0 && `TRACE asked the AI ${calls} ${calls === 1 ? 'time' : 'times'}. `}
        {ai.length === 0
          ? 'The AI suggested no usable plan.'
          : `It suggested ${ai.length} ${ai.length === 1 ? 'plan' : 'plans'}, and the engine checked each one:`}
      </p>
      {ai.length > 0 && (
        <ul aria-label="AI ideas in this run" className="space-y-2">
          {ai.map((s) => (
            <AiIdea key={s.scenario_id} idea={s} because={rejected.get(s.scenario_id)?.because} winner={winner} world={world} />
          ))}
        </ul>
      )}
    </>
  )
}

function AiIdea({
  idea,
  because,
  winner,
  world,
}: {
  idea: ScenarioSummary
  because: string | undefined
  winner: ScenarioSummary | undefined
  world: WorldIndex | undefined
}) {
  const picked = winner?.scenario_id === idea.scenario_id
  const verdict = !idea.feasible
    ? `Thrown out by the engine: ${because ?? 'it breaks one of the network rules'}.`
    : picked
      ? `It works and it is the cheapest: TRACE recommends it (${formatEur(idea.metrics.objective_eur)}).`
      : winner
        ? `It works, but costs ${formatEur(idea.metrics.objective_eur)}, ${formatEur(idea.metrics.objective_eur - winner.metrics.objective_eur)} more than TRACE's fix.`
        : `It works and costs ${formatEur(idea.metrics.objective_eur)}.`
  const Icon = idea.feasible ? CircleCheck : CircleX
  return (
    <li className="flex gap-3 rounded-lg border border-border bg-surface-2 p-3">
      <Icon className={cn('mt-0.5 size-5 shrink-0', idea.feasible ? 'text-recovery' : 'text-danger')} aria-hidden />
      <div>
        <p className="font-medium">{labelIdsIn(planLabel(idea), world).replace(/^\w/, (c) => c.toUpperCase())}</p>
        <p className="text-[13px] text-muted-foreground">{verdict}</p>
      </div>
    </li>
  )
}

// ------------------------------------------------------------------------------- benchmark

function Benchmark() {
  const report = useQuery({ queryKey: ['benchmark-latest'], queryFn: ({ signal }) => getLatestBenchmark({ signal }), retry: false })
  return (
    <section aria-labelledby="bench-h" className="space-y-4">
      <div>
        <h2 id="bench-h" className="text-[17px] font-semibold tracking-tight">
          The AI against TRACE's search
        </h2>
        <p className="mt-1 text-[13px] text-muted-foreground">
          The latest benchmark: the same breakdowns given to every approach, each plan's cost computed by the engine.
        </p>
      </div>
      {report.isPending && <LoadingState label="Loading the latest benchmark…" />}
      {report.isError && (
        <p className="rounded-card border border-border bg-card p-4 text-[13px] text-muted-foreground shadow-card" role="status">
          {report.error instanceof ApiRequestError && report.error.code === 'NOT_FOUND'
            ? 'No benchmark results are available here yet, so no numbers are shown.'
            : 'The benchmark could not be loaded right now, so no numbers are shown.'}
        </p>
      )}
      {report.data && <BenchmarkResults report={report.data} />}
    </section>
  )
}

function BenchmarkResults({ report }: { report: BenchmarkReport }) {
  const rows = caseRows(report)
  const ai = hasAi(rows)
  const aiVsSearch = compare(rows, 'llm', 'search')
  const biggerVsSearch = compare(rows, 'search_expanded', 'search')
  const intake = intakeSummary(report)
  const shown = APPROACHES.filter((a) => a.key !== 'llm' || ai)

  return (
    <>
      <div className="grid gap-3 md:grid-cols-2">
        <Finding icon={Cpu} title="The AI's ideas">
          {ai ? aiSentence(aiVsSearch) : 'This benchmark ran without the AI, so it has no AI results.'}
        </Finding>
        <Finding icon={ShieldCheck} title="Understanding written reports">
          {intake.total > 0
            ? `${intake.correct} of ${intake.total} test reports were handled as expected: TRACE asked a question exactly when a detail was missing or unclear.`
            : 'This benchmark did not test written reports.'}
        </Finding>
      </div>

      {/* relative: keeps the absolutely positioned sr-only caption inside the scroll box (else
          it widens the page on phones) */}
      <div className="relative overflow-x-auto rounded-card border border-border bg-card p-2 shadow-card">
        <table className="w-full text-left text-[13px]">
          <caption className="sr-only">Cost of each approach per test case, computed by the engine</caption>
          <thead>
            <tr className="bg-surface-2 text-[12px] text-muted-foreground">
              <th scope="col" className="rounded-l-md px-3 py-2 font-medium">
                Test case
              </th>
              {shown.map((a) => (
                <th key={a.key} scope="col" className="px-3 py-2 text-right font-medium last:rounded-r-md">
                  {a.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {rows.map((row) => (
              <tr key={row.id}>
                <th scope="row" className="px-3 py-2.5 font-normal">
                  {row.label}
                  {row.heldOut && <span className="ml-2 text-xs text-muted-foreground">(held out)</span>}
                </th>
                {shown.map((a) => (
                  <CostCell key={a.key} cell={row.cells[a.key]} row={row} />
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-[12px] text-muted-foreground">
        <span className="mr-1 rounded-full border border-border bg-card px-1.5 py-0.5 font-mono">{report.origin}</span>
        Computed by the deterministic engine. Cheapest per case in bold. "Held out" cases were not used while the
        approaches were tuned. {metaLine(report)}
      </p>

      <section aria-labelledby="claims-h" className="rounded-card border border-border bg-card p-5 shadow-card">
        <h3 id="claims-h" className="flex items-center gap-2 text-[15px] font-semibold">
          <Info className="size-5 text-muted-foreground" aria-hidden /> What we do not claim
        </h3>
        <ul className="mt-3 list-disc space-y-1.5 pl-5 text-[13px]">
          <li>
            Not "optimal": TRACE's search is bounded.
            {biggerVsSearch.cheaper > 0 &&
              ` A bigger search found a cheaper plan in ${biggerVsSearch.cheaper} of ${biggerVsSearch.cases} cases.`}
          </li>
          {ai && <li>Not "the AI finds better fixes": the table above is the evidence.</li>}
          <li>Not real-world savings: every network and cost here is synthetic.</li>
        </ul>
      </section>
    </>
  )
}

function metaLine(report: BenchmarkReport): string {
  const m = report.meta
  const when = m ? new Date(m.created_at).toISOString().slice(0, 10) : report.run_id.slice(0, 8).replace(/(\d{4})(\d{2})(\d{2})/, '$1-$2-$3')
  return [
    `Run ${when}`,
    m && `engine ${m.engine_version}`,
    report.model && `AI model ${report.model}`,
    m && `${m.case_count} cases`,
    m?.git_commit && `commit ${m.git_commit}`,
  ]
    .filter(Boolean)
    .join(' · ')
    .concat('.')
}

function CostCell({ cell, row }: { cell: Cell; row: CaseRow }) {
  if (cell.kind === 'missing') return <td className="px-3 py-2 text-right text-muted-foreground">–</td>
  if (cell.kind === 'none') return <td className="px-3 py-2 text-right text-muted-foreground">no plan</td>
  const best = cell.eur === row.best
  return (
    <td className={cn('figure px-3 py-2.5 text-right font-mono', best && 'font-semibold text-success')}>
      {formatEur(cell.eur)}
      {best && <span className="sr-only"> (cheapest)</span>}
    </td>
  )
}

function Finding({ icon: Icon, title, children }: { icon: typeof Cpu; title: string; children: React.ReactNode }) {
  return (
    <div className="rounded-card border border-border bg-card p-5 shadow-card">
      <p className="flex items-center gap-2 text-[15px] font-semibold">
        <Icon className="size-4 text-primary" aria-hidden /> {title}
      </p>
      <p className="mt-2 text-[13px]">{children}</p>
    </div>
  )
}
