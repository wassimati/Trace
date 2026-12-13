import { useState } from 'react'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis, type TooltipContentProps } from 'recharts'
import type { NameType, ValueType } from 'recharts/types/component/DefaultTooltipContent'
import { formatEur } from '@/features/trace/eventDisplay'
import { Card } from '@/ui/card'
import { cn } from '@/ui/utils'
import { useReducedMotion } from '@/ui/useReducedMotion'
import { costTimeline, type CostPoint, type PlanKey } from './costTimeline'
import { formatSimTime } from './demo'
import { PLAN_NAME } from './useOverview'
import type { ScenarioDetail } from '@/api/types'

/** Colour AND line style per plan: the difference never rests on colour alone. */
const LINE: Record<PlanKey, { stroke: string; dash?: string; width: number }> = {
  doNothing: { stroke: 'var(--trace-chart-critical)', dash: '6 4', width: 2 },
  quickFix: { stroke: 'var(--trace-chart-warning)', dash: '2 3', width: 2 },
  trace: { stroke: 'var(--trace-chart-3)', width: 2.5 },
}
const ORDER: PlanKey[] = ['doNothing', 'quickFix', 'trace']

function Swatch({ plan }: { plan: PlanKey }) {
  const l = LINE[plan]
  return (
    <svg aria-hidden width="22" height="8" className="shrink-0">
      <line x1="1" y1="4" x2="21" y2="4" stroke={l.stroke} strokeWidth={l.width} strokeDasharray={l.dash} strokeLinecap="round" />
    </svg>
  )
}

function ChartTooltip({ active, payload, label }: TooltipContentProps<ValueType, NameType>) {
  if (!active || !payload?.length) return null
  return (
    <div className="rounded-lg border border-border bg-card p-3 text-sm shadow-card">
      <p className="font-medium">{formatSimTime(Number(label))}</p>
      <ul className="mt-1 space-y-0.5">
        {payload.map((p) => (
          <li key={String(p.dataKey)} className="flex items-center gap-2">
            <Swatch plan={p.dataKey as PlanKey} />
            <span className="text-muted-foreground">{PLAN_NAME[p.dataKey as PlanKey]}</span>
            <span className="ml-auto pl-4 font-medium tabular-nums">{formatEur(Number(p.value))}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

/**
 * "Disruption cost over the day": the running cost of each plan, with a hover tooltip. Built
 * from each plan's engine results (see costTimeline.ts); the footnote says so.
 */
export function CostChart({ details, decisionTime }: { details: Partial<Record<PlanKey, ScenarioDetail>>; decisionTime: number }) {
  const reduced = useReducedMotion()
  const plans = ORDER.filter((p) => details[p])
  const [hidden, setHidden] = useState<Set<PlanKey>>(new Set())
  const points: CostPoint[] = costTimeline(details, decisionTime)
  const toggle = (p: PlanKey) =>
    setHidden((h) => {
      const next = new Set(h)
      if (next.has(p)) next.delete(p)
      else next.add(p)
      return next
    })

  return (
    <Card className="h-full" title="Disruption cost over the day" subtitle="What each plan has cost so far, hour by hour.">
      <div role="group" aria-label="Plans shown in the chart" className="flex flex-wrap gap-2">
        {plans.map((p) => (
          <button
            key={p}
            type="button"
            aria-pressed={!hidden.has(p)}
            onClick={() => toggle(p)}
            className={cn(
              'flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none',
              hidden.has(p) ? 'border-border text-muted-foreground line-through' : 'border-border-strong bg-card',
            )}
          >
            <Swatch plan={p} />
            {PLAN_NAME[p]}
          </button>
        ))}
      </div>
      <div className="mt-4 h-64" aria-hidden>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={points} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid stroke="var(--trace-chart-grid)" vertical={false} />
            <XAxis
              dataKey="t"
              type="number"
              domain={['dataMin', 'dataMax']}
              tickFormatter={(t: number) => formatSimTime(t)}
              tick={{ fontSize: 11, fill: 'var(--trace-text-muted)' }}
              tickLine={false}
              stroke="var(--trace-border)"
            />
            <YAxis
              tickFormatter={(v: number) => formatEur(v)}
              tick={{ fontSize: 11, fill: 'var(--trace-text-muted)' }}
              width={60}
              axisLine={false}
              tickLine={false}
            />
            <Tooltip content={ChartTooltip} />
            {plans
              .filter((p) => !hidden.has(p))
              .map((p) => (
                <Line
                  key={p}
                  dataKey={p}
                  name={PLAN_NAME[p]}
                  type="stepAfter"
                  stroke={LINE[p].stroke}
                  strokeWidth={LINE[p].width}
                  strokeDasharray={LINE[p].dash}
                  dot={false}
                  isAnimationActive={!reduced}
                />
              ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <p className="mt-3 text-xs text-muted-foreground">
        Built from each plan's results: actions cost from {formatSimTime(decisionTime)}; a late delivery counts when it
        arrives, a missed one at its deadline.
      </p>
      <details className="mt-2 text-sm">
        <summary className="cursor-pointer rounded text-primary focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
          Show as table
        </summary>
        <table className="mt-2 w-full text-left tabular-nums">
          <caption className="sr-only">Cost of each plan over the day</caption>
          <thead>
            <tr className="text-muted-foreground">
              <th scope="col" className="py-1 font-medium">
                Time
              </th>
              {plans.map((p) => (
                <th key={p} scope="col" className="py-1 font-medium">
                  {PLAN_NAME[p]}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {points.map((row) => (
              <tr key={row.t} className="border-t border-border">
                <th scope="row" className="py-1 font-normal">
                  {formatSimTime(row.t)}
                </th>
                {plans.map((p) => (
                  <td key={p} className="py-1">
                    {formatEur(row[p] ?? 0)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </Card>
  )
}
