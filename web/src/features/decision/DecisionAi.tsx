import { useMutation, useQuery } from '@tanstack/react-query'
import { MessageSquare, TriangleAlert } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import type { Action, AnalysisView } from '@/api/types'
import { AiSourceNote } from './AiSourceNote'
import {
  askCopilot,
  evaluateMyPlan,
  getAttribution,
  getScenarioDetail,
  getWhyNot,
  listNetwork,
  type MyPlanDetail,
} from '@/api/v2'
import { describeAction } from '@/features/scenarios/scenarioDisplay'
import { Button } from '@/ui/primitives/button'
import { LoadingState } from '@/ui/states'
import { aiErrorText } from './describeIncident'
import { qk } from '@/api/queryKeys'

const eur = (minor: number, currency = 'EUR') =>
  new Intl.NumberFormat('en-IE', { style: 'currency', currency }).format(minor / 100)

// Metric keys of ContrastiveExplanation.deltas (app.recovery.explain); unknown keys are shown as sent.
const METRICS: Record<string, { label: string; money?: boolean; unit?: string }> = {
  objective_minor: { label: 'Total cost', money: true },
  critical_breaches: { label: 'Critical shipments missed or late' },
  total_late_min: { label: 'Total lateness', unit: 'min' },
  unfulfilled: { label: 'Shipments not delivered' },
  action_count: { label: 'Actions' },
}
const metricValue = (metric: string, value: number) => {
  const m = METRICS[metric]
  if (m?.money) return eur(value)
  return m?.unit ? `${value} ${m.unit}` : String(value)
}

const signedEur = (minor: number, currency = 'EUR') => `${minor > 0 ? '+' : ''}${eur(minor, currency)}`

function ErrorLine({ error }: { error: unknown }) {
  return (
    <p role="alert" className="text-sm text-destructive">
      {aiErrorText(error)}
    </p>
  )
}

function Unverified() {
  return (
    <p className="flex items-center gap-2 text-sm text-warning">
      <TriangleAlert className="size-4 shrink-0" aria-hidden /> TRACE could not verify every figure in this answer against
      the engine's evidence.
    </p>
  )
}

/**
 * Explanations and AI for one finished analysis (AI-10 why-not and attribution, AI-11 my plan,
 * AI-14 copilot). Every figure shown is computed by the deterministic engine; the language
 * model, when the server has it on, only reads the operator's question. Nothing here approves
 * or changes anything.
 */
export function DecisionAi({ orgId, analysis, canRun }: { orgId: string; analysis: AnalysisView; canRun: boolean }) {
  const recommended = analysis.recommended_plan_id ?? null
  const others = analysis.scenarios.filter((s) => s.plan_id !== recommended)
  return (
    <div className="space-y-4 rounded-md border border-border p-4">
      <h3 className="text-base font-semibold">Understand the result</h3>
      {recommended && <Attribution orgId={orgId} analysisId={analysis.analysis_id} planId={recommended} analysis={analysis} />}
      {recommended && others.length > 0 && <WhyNot orgId={orgId} analysisId={analysis.analysis_id} planIds={others.map((s) => s.plan_id)} />}
      {canRun && <MyPlan orgId={orgId} analysisId={analysis.analysis_id} />}
      <Copilot orgId={orgId} analysisId={analysis.analysis_id} />
    </div>
  )
}

function Attribution({ orgId, analysisId, planId, analysis }: { orgId: string; analysisId: string; planId: string; analysis: AnalysisView }) {
  const [open, setOpen] = useState(false)
  const scenarioId = analysis.scenarios.find((s) => s.plan_id === planId)?.scenario_id
  const attribution = useQuery({
    queryKey: qk.v2.attribution(orgId, analysisId, planId),
    queryFn: ({ signal }) => getAttribution(orgId, analysisId, planId, { signal }),
    retry: false,
    enabled: open,
  })
  const detail = useQuery({
    queryKey: qk.v2.scenario(orgId, analysisId, scenarioId),
    queryFn: ({ signal }) => getScenarioDetail(orgId, analysisId, scenarioId!, { signal }),
    retry: false,
    enabled: open && scenarioId !== undefined,
  })
  const actions: Action[] = detail.data?.plan.actions ?? []
  return (
    <section className="space-y-2">
      <Button size="sm" variant="outline" aria-expanded={open} onClick={() => setOpen(!open)}>
        What each action does
      </Button>
      {open && attribution.isPending && <LoadingState label="Testing the plan without each action…" />}
      {open && attribution.isError && <ErrorLine error={attribution.error} />}
      {open && attribution.data && (
        <>
          {attribution.data.contributions.length === 0 ? (
            <p className="text-sm text-muted-foreground">This plan has no actions to compare.</p>
          ) : (
            <ul className="divide-y divide-border rounded-md border border-border text-sm">
              {attribution.data.contributions.map((c) => (
                <li key={c.action_index} className="flex flex-wrap justify-between gap-3 px-3 py-2">
                  <span>
                    {(() => {
                      const action = actions[c.action_index]
                      return action ? describeAction(action) : `Action ${c.action_index + 1}`
                    })()}
                  </span>
                  <span className="text-muted-foreground">
                    without it: {signedEur(c.objective_delta.amount_minor, c.objective_delta.currency ?? 'EUR')}
                    {c.critical_breaches_delta !== 0 && ` · ${c.critical_breaches_delta > 0 ? '+' : ''}${c.critical_breaches_delta} critical`}
                    {c.objective_delta.amount_minor < 0 && ' · cheaper without it, but that variant may break a rule'}
                  </span>
                </li>
              ))}
            </ul>
          )}
          <p className="text-xs text-muted-foreground">
            Each line is the engine's result for the plan with that one action left out ({attribution.data.method}).
            A lower cost without an action does not mean the plan is better without it: the variant can be
            one the rules do not allow, which this view cannot show yet.
          </p>
        </>
      )}
    </section>
  )
}

function WhyNot({ orgId, analysisId, planIds }: { orgId: string; analysisId: string; planIds: string[] }) {
  const [planId, setPlanId] = useState<string | null>(null)
  const why = useQuery({
    queryKey: qk.v2.whyNot(orgId, analysisId, planId),
    queryFn: ({ signal }) => getWhyNot(orgId, analysisId, planId!, { signal }),
    retry: false,
    enabled: planId !== null,
  })
  return (
    <section className="space-y-2">
      <label className="flex flex-wrap items-center gap-2 text-sm font-medium">
        Why not this plan?
        <select
          value={planId ?? ''}
          onChange={(e) => setPlanId(e.target.value || null)}
          className="h-8 rounded-md border border-input bg-background px-2 text-sm font-normal"
        >
          <option value="">Choose a plan…</option>
          {planIds.map((id) => (
            <option key={id} value={id}>
              {id}
            </option>
          ))}
        </select>
      </label>
      {planId && why.isPending && <LoadingState label="Comparing the two plans…" />}
      {planId && why.isError && <ErrorLine error={why.error} />}
      {planId && why.data && (
        <div className="space-y-2 text-sm">
          <ul className="list-disc space-y-1 pl-5">
            {why.data.decisive_differences.map((d, i) => (
              <li key={i}>{d}</li>
            ))}
          </ul>
          {why.data.deltas.length > 0 && (
            <table className="text-sm">
              <thead>
                <tr className="text-left text-muted-foreground">
                  <th className="pr-4 font-medium">Measure</th>
                  <th className="pr-4 font-medium">Recommended</th>
                  <th className="font-medium">{why.data.alternative_plan_id}</th>
                </tr>
              </thead>
              <tbody>
                {why.data.deltas.map((d) => (
                  <tr key={d.metric}>
                    <td className="pr-4">{METRICS[d.metric]?.label ?? d.metric}</td>
                    <td className="pr-4">{metricValue(d.metric, d.chosen)}</td>
                    <td>{metricValue(d.metric, d.alternative)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {!why.data.grounded && <Unverified />}
        </div>
      )}
    </section>
  )
}

type Draft = { type: 'HOLD_DEPARTURE'; leg: string; minutes: string } | { type: 'REASSIGN_LEGS'; leg: string; vehicle: string; driver: string }

function MyPlan({ orgId, analysisId }: { orgId: string; analysisId: string }) {
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState<Draft>({ type: 'HOLD_DEPARTURE', leg: '', minutes: '30' })
  const network = (entity: 'legs' | 'vehicles' | 'drivers') => ({
    queryKey: qk.v2.networkEntity(orgId, entity),
    queryFn: ({ signal }: { signal: AbortSignal }) => listNetwork(orgId, entity, { signal }),
    retry: false,
    enabled: open,
  })
  const legs = useQuery(network('legs'))
  const vehicles = useQuery(network('vehicles'))
  const drivers = useQuery(network('drivers'))
  const run = useMutation({
    mutationFn: (actions: Action[]) => evaluateMyPlan(orgId, analysisId, actions),
  })
  const pick = (value: string, first: string | undefined) => value || first || ''
  const submit = (e: FormEvent) => {
    e.preventDefault()
    const leg = pick(draft.leg, legs.data?.[0]?.id)
    const action: Action =
      draft.type === 'HOLD_DEPARTURE'
        ? { type: 'HOLD_DEPARTURE', leg_id: leg, minutes: Number(draft.minutes) }
        : {
            type: 'REASSIGN_LEGS',
            leg_ids: [leg],
            vehicle_id: pick(draft.vehicle, vehicles.data?.[0]?.id),
            driver_id: pick(draft.driver, drivers.data?.[0]?.id),
          }
    run.mutate([action])
  }
  const select = 'h-8 rounded-md border border-input bg-background px-2 text-sm font-normal'
  return (
    <section className="space-y-2">
      <Button size="sm" variant="outline" aria-expanded={open} onClick={() => setOpen(!open)}>
        Try my own plan
      </Button>
      {open && (
        <form onSubmit={submit} className="flex flex-wrap items-end gap-3 text-sm">
          <label className="flex flex-col gap-1 font-medium">
            Action
            <select
              className={select}
              value={draft.type}
              onChange={(e) =>
                setDraft(
                  e.target.value === 'HOLD_DEPARTURE'
                    ? { type: 'HOLD_DEPARTURE', leg: draft.leg, minutes: '30' }
                    : { type: 'REASSIGN_LEGS', leg: draft.leg, vehicle: '', driver: '' },
                )
              }
            >
              <option value="HOLD_DEPARTURE">Hold a trip</option>
              <option value="REASSIGN_LEGS">Give a trip to another truck</option>
            </select>
          </label>
          <label className="flex flex-col gap-1 font-medium">
            Trip
            <select className={select} value={pick(draft.leg, legs.data?.[0]?.id)} onChange={(e) => setDraft({ ...draft, leg: e.target.value })}>
              {legs.data?.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.id}
                </option>
              ))}
            </select>
          </label>
          {draft.type === 'HOLD_DEPARTURE' ? (
            <label className="flex flex-col gap-1 font-medium">
              Hold (min)
              <input
                type="number"
                min={1}
                max={720}
                className={`${select} w-24`}
                value={draft.minutes}
                onChange={(e) => setDraft({ ...draft, minutes: e.target.value })}
              />
            </label>
          ) : (
            <>
              <label className="flex flex-col gap-1 font-medium">
                Truck
                <select
                  className={select}
                  value={pick(draft.vehicle, vehicles.data?.[0]?.id)}
                  onChange={(e) => setDraft({ ...draft, vehicle: e.target.value })}
                >
                  {vehicles.data?.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.id}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex flex-col gap-1 font-medium">
                Driver
                <select
                  className={select}
                  value={pick(draft.driver, drivers.data?.[0]?.id)}
                  onChange={(e) => setDraft({ ...draft, driver: e.target.value })}
                >
                  {drivers.data?.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.id}
                    </option>
                  ))}
                </select>
              </label>
            </>
          )}
          <Button type="submit" size="sm" disabled={run.isPending || !legs.data?.length}>
            Test it
          </Button>
          {(legs.isError || vehicles.isError || drivers.isError) && (
            <p role="alert" className="w-full text-destructive">
              The network could not be loaded: {aiErrorText(legs.error ?? vehicles.error ?? drivers.error)}
            </p>
          )}
        </form>
      )}
      {open && run.isPending && <LoadingState label="The engine is testing your plan…" />}
      {open && run.isError && <ErrorLine error={run.error} />}
      {open && run.data && <MyPlanResult detail={run.data} />}
    </section>
  )
}

function MyPlanResult({ detail }: { detail: MyPlanDetail }) {
  const m = detail.result.metrics
  const cmp = detail.comparison
  const delta = (metric: string) => cmp.deltas.find((d) => d.metric === metric)
  const cost = delta('objective_minor')
  const same = detail.matches_plan_id !== null && detail.matches_plan_id === cmp.chosen_plan_id
  return (
    <div role="status" className="space-y-1 rounded-md border border-border px-3 py-2 text-sm">
      <p>
        <span className="font-medium">{eur(Math.round(m.objective_eur * 100))}</span>
        <span className="ml-2 text-muted-foreground">
          {m.on_time} on time · {m.late} late · {m.unfulfilled} missed
          {!detail.result.feasible && ' · not workable'}
        </span>
      </p>
      {detail.result.violations.length > 0 && (
        <ul className="list-disc pl-5 text-destructive">
          {detail.result.violations.map((v, i) => (
            <li key={i}>{v.message}</li>
          ))}
        </ul>
      )}
      <div data-testid="my-plan-comparison" className="border-t border-border pt-1">
        {same ? (
          <p>This is the recommended plan.</p>
        ) : cost ? (
          <p>
            Against the recommendation ({eur(cost.chosen)}):{' '}
            <span className="font-medium">
              {cost.alternative === cost.chosen
                ? 'same cost'
                : cost.alternative > cost.chosen
                  ? `${eur(cost.alternative - cost.chosen)} more`
                  : `${eur(cost.chosen - cost.alternative)} less`}
            </span>
            {(() => {
              const b = delta('critical_breaches')
              return b && b.alternative !== b.chosen
                ? ` · critical deliveries missed: yours ${b.alternative}, recommended ${b.chosen}`
                : ''
            })()}
          </p>
        ) : null}
        {!same && cmp.decisive_differences.length > 0 && (
          <ul className="list-disc pl-5 text-muted-foreground">
            {cmp.decisive_differences.slice(0, 4).map((t, i) => (
              <li key={i}>{t.replace(/\s*\[[^\]]*\]/g, '')}</li>
            ))}
          </ul>
        )}
      </div>
      <p className="text-xs text-muted-foreground">Tested only: your plan is not saved or approved. Origin: {detail.result.origin}.</p>
    </div>
  )
}

function Copilot({ orgId, analysisId }: { orgId: string; analysisId: string }) {
  const [text, setText] = useState('')
  const ask = useMutation({ mutationFn: (q: string) => askCopilot(orgId, analysisId, q) })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (text.trim()) ask.mutate(text.trim())
  }
  return (
    <section aria-label="Copilot" className="space-y-2">
      <form onSubmit={submit} className="flex flex-wrap items-end gap-2">
        <label className="flex min-w-64 flex-1 flex-col gap-1 text-sm font-medium">
          <span className="flex items-center gap-2">
            <MessageSquare className="size-4" aria-hidden /> Ask about this result
          </span>
          <input
            value={text}
            maxLength={2000}
            onChange={(e) => setText(e.target.value)}
            placeholder="Why is the recommended plan cheaper?"
            className="h-9 rounded-md border border-input bg-background px-3 text-sm font-normal"
          />
        </label>
        <Button type="submit" size="sm" disabled={ask.isPending || !text.trim()}>
          Ask
        </Button>
      </form>
      <p className="text-xs text-muted-foreground">Answers come from the simulation engine; the AI only reads your question.</p>
      {ask.isPending && <LoadingState label="Looking it up…" />}
      {ask.isError && <ErrorLine error={ask.error} />}
      {ask.data && (
        <div role="status" className="rounded-md bg-muted px-3 py-2 text-sm">
          <p className="whitespace-pre-line">{ask.data.text}</p>
          {ask.data.evidence_ids.length > 0 && (
            <p className="mt-1 text-xs text-muted-foreground">Evidence: {ask.data.evidence_ids.join(', ')}</p>
          )}
          <AiSourceNote source={ask.data.source} />
        </div>
      )}
    </section>
  )
}
