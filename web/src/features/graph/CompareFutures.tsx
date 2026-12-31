import { Pause, Play, Sparkles, Zap } from 'lucide-react'
import { useMemo } from 'react'
import type { ScenarioSummary } from '@/api/types'
import { formatEur } from '@/features/trace/eventDisplay'
import { playbackStops } from '@/features/timeline/playback'
import { formatMinutes } from '@/features/timeline/time'
import { usePlayback } from '@/features/timeline/usePlayback'
import { useWorkspace } from '@/state/workspace'
import { cn } from '@/ui/utils'
import { verdict, type LeftKind, type VerdictTone } from './compare'
import { DependencyGraph } from './DependencyGraph'
import { MapKey } from './MapKey'
import { OriginBadge } from './OriginBadge'
import type { LayoutInput } from './layout'
import { affectedSubgraph, applyScenario } from './overlay'
import type { ScenarioDetail, WorldGraph } from './types'

const TONE: Record<VerdictTone, string> = {
  danger: 'border-danger bg-danger-soft text-danger',
  warning: 'border-warning bg-warning-soft text-warning',
  success: 'border-success bg-success-soft text-success',
}

const LEFT_TITLE: Record<LeftKind, string> = {
  'quick-fix': 'The quick fix',
  'no-action': 'Doing nothing',
}

export interface CompareFuturesProps {
  graph: WorldGraph
  left: ScenarioDetail
  leftKind: LeftKind
  right: ScenarioDetail
  /** Summaries carry the ranked metrics; details carry the simulation. */
  leftSummary: ScenarioSummary
  rightSummary: ScenarioSummary
}

/**
 * Quick fix vs TRACE: the same breakdown, two futures, one clock. Both graphs read the shared
 * time cursor, so "Play the day" replays both plans in step and the moment the quick fix
 * breaks a later delivery is visible next to TRACE's plan, which does not.
 */
export function CompareFutures({ graph, left, leftKind, right, leftSummary, rightSummary }: CompareFuturesProps) {
  const timeCursor = useWorkspace((s) => s.timeCursor)
  const stops = useMemo(
    () => playbackStops([...left.result.events, ...right.result.events]),
    [left, right],
  )
  const { playing, play, pause, seek } = usePlayback('compare', stops)

  // Both sides show the same boxes (everything either plan touches, plus direct context) laid
  // out once from both plans together, so each box sits in the same place on both sides.
  const { focusIds, layoutFrom } = useMemo(() => {
    const ids = new Set<string>()
    const edges = new Map<string, LayoutInput['edges'][number]>()
    for (const d of [left, right]) {
      const sub = affectedSubgraph(applyScenario(graph, d))
      for (const n of sub.nodes) ids.add(n.id)
      for (const e of sub.edges) edges.set(e.id, { id: e.id, source: e.source, target: e.target })
    }
    const layout: LayoutInput = { nodes: [...ids].map((id) => ({ id })), edges: [...edges.values()] }
    return { focusIds: ids as ReadonlySet<string>, layoutFrom: layout }
  }, [graph, left, right])

  const first = stops[0]
  const last = stops[stops.length - 1]
  const cursor = timeCursor ?? last ?? 0

  return (
    <section aria-labelledby="compare-h" className="space-y-3 rounded-lg border bg-card p-4" data-testid="compare-futures">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="compare-h" className="text-lg font-semibold tracking-tight">
            {LEFT_TITLE[leftKind]} vs TRACE: same breakdown, two futures
          </h2>
          <p className="text-sm text-muted-foreground">
            The engine simulated both plans on their own copy of the day. Press play and watch what each one leads to.
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs">
          <button
            type="button"
            className="inline-flex items-center gap-1 rounded border border-primary bg-primary px-3 py-1.5 font-semibold text-primary-foreground"
            onClick={playing ? pause : play}
            aria-pressed={playing}
            data-testid="compare-play"
          >
            {playing ? <Pause className="size-3.5" aria-hidden /> : <Play className="size-3.5" aria-hidden />}
            {playing ? 'Pause' : 'Play both days'}
          </button>
          <button
            type="button"
            className="rounded border px-2 py-1.5 disabled:opacity-40"
            disabled={timeCursor === null}
            onClick={() => seek(null)}
          >
            End of day
          </button>
        </div>
      </div>

      {first !== undefined && last !== undefined && (
        <div className="flex items-center gap-3">
          <span className="font-mono text-sm font-medium whitespace-nowrap" aria-live="polite" data-testid="compare-time">
            {timeCursor === null ? `End of day (${formatMinutes(last)})` : formatMinutes(cursor)}
          </span>
          <input
            type="range"
            aria-label="Time of day, both plans"
            aria-valuetext={formatMinutes(cursor)}
            min={first}
            max={last}
            step={5}
            value={cursor}
            onChange={(e) => seek(Number(e.target.value))}
            className="w-full accent-[var(--trace-primary)]"
          />
        </div>
      )}

      <MapKey />

      <div className="grid gap-3 lg:grid-cols-2">
        <Side
          tone="quick"
          title={LEFT_TITLE[leftKind]}
          summary={leftSummary}
          detail={left}
          graph={graph}
          focusIds={focusIds}
          layoutFrom={layoutFrom}
        />
        <Side
          tone="trace"
          title="TRACE's plan"
          summary={rightSummary}
          detail={right}
          graph={graph}
          focusIds={focusIds}
          layoutFrom={layoutFrom}
        />
      </div>
    </section>
  )
}

function Side({
  tone,
  title,
  summary,
  detail,
  graph,
  focusIds,
  layoutFrom,
}: {
  tone: 'quick' | 'trace'
  title: string
  summary: ScenarioSummary
  detail: ScenarioDetail
  graph: WorldGraph
  focusIds: ReadonlySet<string>
  layoutFrom: LayoutInput
}) {
  const Icon = tone === 'trace' ? Sparkles : Zap
  return (
    <div
      className={cn('flex flex-col gap-2 rounded-md border-2 p-3', tone === 'trace' ? 'border-recovery/50' : 'border-warning/50')}
      data-testid={`compare-${tone}`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <p
            className={cn(
              'flex items-center gap-1 text-xs font-semibold tracking-wider uppercase',
              tone === 'trace' ? 'text-recovery' : 'text-warning',
            )}
          >
            <Icon className="size-3.5" aria-hidden />
            {title}
          </p>
          <p className="text-sm font-medium" data-testid={`compare-${tone}-label`}>
            {summary.label}
          </p>
        </div>
        <div className="shrink-0 text-right">
          <p className="font-mono text-2xl font-semibold" data-testid={`compare-${tone}-cost`}>
            {formatEur(summary.metrics.objective_eur)}
          </p>
          <OriginBadge origin={detail.result.origin} />
        </div>
      </div>
      <ul className="flex flex-wrap gap-1.5 text-xs" aria-label={`${title}: outcome at the end of the day`}>
        {verdict(summary.metrics).map((v) => (
          <li key={v.text} className={cn('rounded-full border px-2 py-0.5 font-medium', TONE[v.tone])}>
            {v.text}
          </li>
        ))}
      </ul>
      <div className="flex h-[380px] flex-col [&>section]:min-h-0 [&>section]:flex-1">
        <DependencyGraph
          graph={graph}
          scenario={detail}
          height={340}
          compact
          focusIds={focusIds}
          layoutFrom={layoutFrom}
          label={`Network: ${title}`}
        />
      </div>
    </div>
  )
}
