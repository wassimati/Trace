import {
  Background,
  Controls,
  MarkerType,
  ReactFlow,
  useReactFlow,
  type EdgeTypes,
  type Node,
  type NodeChangeset,
  type NodeTypes,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { useCallback, useEffect, useMemo, useRef, useState, type RefObject } from 'react'
import { statusAt } from '@/features/timeline/derive'
import { useWorkspace } from '@/state/workspace'
import { cn } from '@/ui/utils'
import { ChainSummary } from './ChainSummary'
import { ConstraintEdge, type TraceFlowEdge } from './ConstraintEdge'
import { GraphNodeCard, type TraceFlowNode } from './GraphNodeCard'
import { plainLabel } from './kinds'
import { MapKey } from './MapKey'
import { NODE_HEIGHT, NODE_WIDTH, layoutGraph, type LayoutInput } from './layout'
import { affectedSubgraph, applyScenario, type ViewGraph } from './overlay'
import { STATUS_STYLE } from './status'
import { chainRole, chainStory, isChainEdge, type ChainRole } from './story'
import type { NodeStatus, ScenarioDetail, WorldGraph } from './types'

/**
 * Invisible box holding the place of a node that only the other graph of a comparison has, so
 * both graphs fit the same area at the same zoom and every box lines up across them.
 */
function PlaceholderNode() {
  return <div aria-hidden style={{ width: NODE_WIDTH, height: NODE_HEIGHT, visibility: 'hidden' }} />
}

const nodeTypes: NodeTypes = { trace: GraphNodeCard, placeholder: PlaceholderNode }

type PlaceholderFlowNode = Node<Record<string, never>, 'placeholder'>
type FlowNode = TraceFlowNode | PlaceholderFlowNode
const edgeTypes: EdgeTypes = { trace: ConstraintEdge }
const LEGEND: NodeStatus[] = ['ROOT', 'DELAYED', 'MISSED', 'RECOVERED', 'CANCELLED', 'NORMAL']
// React Flow 13: a bare number is pixels (default '5%'); be explicit.
const FIT_OPTIONS = { padding: '32px' as const }

/**
 * Keeps every node in view: refits whenever the graph structure changes and whenever the
 * canvas is resized (e.g. the inspector grows). Nodes carry explicit width/height, so the
 * fit is exact without waiting for DOM measurement.
 */
function AutoFit({ structureKey, container }: { structureKey: string; container: RefObject<HTMLDivElement | null> }) {
  const { fitView } = useReactFlow()

  useEffect(() => {
    const frame = requestAnimationFrame(() => void fitView(FIT_OPTIONS))
    return () => cancelAnimationFrame(frame)
  }, [structureKey, fitView])

  useEffect(() => {
    const el = container.current
    if (!el) return
    // React Flow updates its own size from its own observer; refit on the next frame so the
    // fit uses the new dimensions, not the stale ones.
    let frame = 0
    const observer = new ResizeObserver(() => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => void fitView(FIT_OPTIONS))
    })
    observer.observe(el)
    return () => {
      cancelAnimationFrame(frame)
      observer.disconnect()
    }
  }, [container, fitView])

  return null
}

export interface DependencyGraphProps {
  graph: WorldGraph
  /** Active scenario (already resolved from workspace.activeScenarioId). null = base world. */
  scenario: ScenarioDetail | null
  /** Minimum panel height in px (header included); the canvas fills what the header leaves. */
  height?: number
  /**
   * Side-by-side use (Quick fix vs TRACE): hides the title, legend, filter and map key, which
   * the parent shows once for both graphs. The chain summary stays: it is per scenario.
   */
  compact?: boolean
  /** Exactly these boxes are shown (both sides of a comparison show the same boxes). */
  focusIds?: ReadonlySet<string>
  /** Accessible name of the graph region. */
  label?: string
  /**
   * Lay boxes out from this structure instead of the shown one, so several graphs share one
   * layout and the same box sits in the same place in each (Quick fix vs TRACE).
   */
  layoutFrom?: LayoutInput
}

/** VIS-01 / VIS-02: interactive dependency graph with scenario overlay and time cursor. */
export function DependencyGraph({
  graph,
  scenario,
  height = 460,
  compact = false,
  focusIds,
  label = 'Dependency graph',
  layoutFrom,
}: DependencyGraphProps) {
  const selectedNodeId = useWorkspace((s) => s.selectedNodeId)
  const timeCursor = useWorkspace((s) => s.timeCursor)
  const affectedOnly = useWorkspace((s) => s.affectedOnly)
  const selectNode = useWorkspace((s) => s.selectNode)
  const canvasRef = useRef<HTMLDivElement>(null)
  const setAffectedOnly = useWorkspace((s) => s.setAffectedOnly)

  // End of day (scenario final statuses) and the network at the replay time.
  const final = useMemo(() => applyScenario(graph, scenario), [graph, scenario])
  const full = useMemo(
    () => (scenario && timeCursor !== null ? applyScenario(graph, scenario, statusAt(scenario, timeCursor)) : final),
    [graph, scenario, timeCursor, final],
  )
  // The story is told from the whole network at the replay time: the filter never changes it.
  const story = useMemo(() => chainStory(full), [full])
  const finalHasChain = useMemo(() => chainStory(final).hasChain, [final])
  // Nothing affected all day (base world): an empty canvas helps nobody, so the filter steps
  // aside and the whole network is shown with a note.
  const chainOnly = affectedOnly && finalHasChain
  // Which boxes are shown comes from the end of the day, not the replay time, so boxes never
  // appear or move while the day plays; only their statuses follow the time cursor.
  const view = useMemo<ViewGraph>(() => {
    if (focusIds) {
      return {
        nodes: full.nodes.filter((n) => focusIds.has(n.id)),
        edges: full.edges.filter((e) => focusIds.has(e.source) && focusIds.has(e.target)),
      }
    }
    if (!chainOnly) return full
    const keep = affectedSubgraph(final)
    const nodeIds = new Set(keep.nodes.map((n) => n.id))
    const edgeIds = new Set(keep.edges.map((e) => e.id))
    return { nodes: full.nodes.filter((n) => nodeIds.has(n.id)), edges: full.edges.filter((e) => edgeIds.has(e.id)) }
  }, [full, final, chainOnly, focusIds])

  // Boxes whose status just changed during replay flash once: the domino you should look at.
  // Previous-value-in-state pattern (no effect, no ref read during render).
  const scenarioKey = scenario?.summary.scenario_id ?? 'base'
  const [flash, setFlash] = useState<{
    view: ViewGraph
    scenarioKey: string
    cursor: number | null
    ids: ReadonlySet<string>
  }>(() => ({ view, scenarioKey, cursor: timeCursor, ids: new Set() }))
  if (flash.view !== view) {
    const ids = new Set<string>()
    // Only a step between two replay times flashes; jumping from the final state back to the
    // start of the day (or switching scenario) is a reset, not a domino.
    if (flash.scenarioKey === scenarioKey && timeCursor !== null && flash.cursor !== null) {
      const before = new Map(flash.view.nodes.map((n) => [n.id, n.status]))
      for (const n of view.nodes) {
        const b = before.get(n.id)
        if (b !== undefined && b !== n.status) ids.add(n.id)
      }
    }
    setFlash({ view, scenarioKey, cursor: timeCursor, ids })
  }
  const roles = useMemo(() => new Map<string, ChainRole>(view.nodes.map((n) => [n.id, chainRole(n)])), [view])

  // Shared-layout boxes this graph does not have: kept as invisible placeholders.
  const placeholders = useMemo(() => {
    if (!layoutFrom) return []
    const shown = new Set(view.nodes.map((n) => n.id))
    return layoutFrom.nodes.map((n) => n.id).filter((id) => !shown.has(id))
  }, [layoutFrom, view])

  // Layout depends only on structure (ids), not on status, so replay never moves nodes.
  const structureKey = useMemo(
    () => view.nodes.map((n) => n.id).join(',') + '|' + view.edges.map((e) => e.id).join(','),
    [view],
  )
  // eslint-disable-next-line react-hooks/exhaustive-deps -- recompute only when structure changes
  const positions = useMemo(() => layoutGraph(layoutFrom ?? view), [layoutFrom, structureKey])

  const nodes = useMemo<FlowNode[]>(
    () => [
      ...view.nodes.map(
        (n): TraceFlowNode => ({
          id: n.id,
          type: 'trace',
          position: positions.get(n.id) ?? { x: 0, y: 0 },
          // Background nodes are dimmed only when there is a chain to stand out against.
          data: {
            node: n,
            role: roles.get(n.id),
            faded: story.hasChain && roles.get(n.id) === 'context',
            justChanged: flash.ids.has(n.id),
          },
          selected: n.id === selectedNodeId,
          // Explicit size so fit-view bounds are exact before/without DOM measurement.
          width: NODE_WIDTH,
          height: NODE_HEIGHT,
          draggable: false,
          connectable: false,
          ariaLabel: `${plainLabel(n)}, ${STATUS_STYLE[n.status].label}`,
        }),
      ),
      ...placeholders.map(
        (id): PlaceholderFlowNode => ({
          id,
          type: 'placeholder',
          position: positions.get(id) ?? { x: 0, y: 0 },
          data: {},
          width: NODE_WIDTH,
          height: NODE_HEIGHT,
          draggable: false,
          connectable: false,
          selectable: false,
          focusable: false,
        }),
      ),
    ],
    [view, positions, selectedNodeId, roles, story.hasChain, flash.ids, placeholders],
  )

  const edges = useMemo<TraceFlowEdge[]>(
    () =>
      view.edges.map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        type: 'trace',
        data: { edge: e, faded: story.hasChain && !isChainEdge(e, roles) },
        selectable: false,
        markerEnd: { type: MarkerType.ArrowClosed, width: 14, height: 14 },
      })),
    [view, roles, story.hasChain],
  )

  // Click and keyboard (Enter/Space on a focused node) both arrive as select changes.
  const onNodesChange = useCallback(
    (changes: NodeChangeset<FlowNode>) => {
      const picked = changes.getByType('select').find((c) => c.selected)
      if (picked) selectNode(picked.id)
    },
    [selectNode],
  )

  return (
    // The minimum height is reserved for the whole panel, not the canvas: when the header
    // grows (summary, key), the canvas gives up the room instead of overflowing the panel.
    <section aria-label={label} style={{ minHeight: height }} className="flex flex-col rounded-lg border bg-card">
      {!compact && (
        <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-2">
          <h2 className="text-sm font-semibold">Chain reaction</h2>
          <div className="flex flex-wrap items-center gap-4 text-xs">
            <ul className="flex flex-wrap items-center gap-3" aria-label="Status legend">
              {LEGEND.map((s) => {
                const st = STATUS_STYLE[s]
                const Icon = st.icon
                return (
                  <li key={s} className={`flex items-center gap-1 ${st.text}`}>
                    <Icon className="size-3.5" aria-hidden />
                    {st.label}
                  </li>
                )
              })}
            </ul>
            <label className="flex cursor-pointer items-center gap-2">
              <input
                type="checkbox"
                checked={affectedOnly}
                onChange={(e) => setAffectedOnly(e.target.checked)}
                className="size-4 accent-[var(--trace-primary)]"
              />
              Affected only
            </label>
          </div>
        </div>
      )}
      {/* Compact (side by side): the same caption height on both sides keeps both canvases, and
          so both zoom levels, identical. */}
      <div className={cn('space-y-2 border-b px-4 py-2', compact && 'min-h-[6.5rem]')}>
        {story.hasChain ? (
          <ChainSummary story={story} />
        ) : chainOnly ? (
          <p className="text-xs text-muted-foreground" data-testid="chain-none">
            Nothing has gone wrong yet at this time.
          </p>
        ) : (
          affectedOnly && (
            <p className="text-xs text-muted-foreground" data-testid="chain-none">
              Nothing is affected yet, so the whole network is shown.
            </p>
          )
        )}
        {!compact && <MapKey />}
      </div>
      <div ref={canvasRef} className="relative min-h-60 flex-1 rounded-b-lg bg-background">
        {view.nodes.length === 0 ? (
          <p className="flex h-full items-center justify-center text-sm text-muted-foreground">
            The network has no nodes to show.
          </p>
        ) : (
          <ReactFlow<FlowNode, TraceFlowEdge>
            key={`${scenario?.summary.scenario_id ?? 'base'}:${chainOnly}`}
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            edgeTypes={edgeTypes}
            onNodesChange={onNodesChange}
            onPaneClick={() => selectNode(null)}
            nodesDraggable={false}
            nodesConnectable={false}
            forceColorMode="light"
            style={{ ['--xy-background-color' as string]: 'var(--trace-background)' }}
            fitView
            fitViewOptions={FIT_OPTIONS}
            minZoom={0.2}
            maxZoom={1.75}
          >
            <AutoFit structureKey={structureKey} container={canvasRef} />
            <Background gap={24} size={1} color="var(--trace-border)" />
            <Controls showInteractive={false} position="bottom-right" />
          </ReactFlow>
        )}
      </div>
    </section>
  )
}
