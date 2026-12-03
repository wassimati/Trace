import {
  Background,
  Controls,
  MarkerType,
  ReactFlow,
  type EdgeTypes,
  type NodeChangeset,
  type NodeTypes,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { useCallback, useMemo } from 'react'
import { statusAt } from '@/features/timeline/derive'
import { useWorkspace } from '@/state/workspace'
import { ConstraintEdge, type TraceFlowEdge } from './ConstraintEdge'
import { GraphNodeCard, type TraceFlowNode } from './GraphNodeCard'
import { layoutGraph } from './layout'
import { affectedSubgraph, applyScenario } from './overlay'
import { STATUS_STYLE } from './status'
import type { NodeStatus, ScenarioDetail, WorldGraph } from './types'

const nodeTypes: NodeTypes = { trace: GraphNodeCard }
const edgeTypes: EdgeTypes = { trace: ConstraintEdge }
const LEGEND: NodeStatus[] = ['ROOT', 'DELAYED', 'MISSED', 'RECOVERED', 'CANCELLED', 'NORMAL']

export interface DependencyGraphProps {
  graph: WorldGraph
  /** Active scenario (already resolved from workspace.activeScenarioId). null = base world. */
  scenario: ScenarioDetail | null
  /** Canvas height in px. Readable at 1440x900 with the default. */
  height?: number
}

/** VIS-01 / VIS-02: interactive dependency graph with scenario overlay and time cursor. */
export function DependencyGraph({ graph, scenario, height = 460 }: DependencyGraphProps) {
  const selectedNodeId = useWorkspace((s) => s.selectedNodeId)
  const timeCursor = useWorkspace((s) => s.timeCursor)
  const affectedOnly = useWorkspace((s) => s.affectedOnly)
  const selectNode = useWorkspace((s) => s.selectNode)
  const setAffectedOnly = useWorkspace((s) => s.setAffectedOnly)

  const view = useMemo(() => {
    const override = scenario && timeCursor !== null ? statusAt(scenario, timeCursor) : undefined
    const full = applyScenario(graph, scenario, override)
    return affectedOnly ? affectedSubgraph(full) : full
  }, [graph, scenario, timeCursor, affectedOnly])

  // Layout depends only on structure (ids), not on status, so replay never moves nodes.
  const structureKey = useMemo(
    () => view.nodes.map((n) => n.id).join(',') + '|' + view.edges.map((e) => e.id).join(','),
    [view],
  )
  // eslint-disable-next-line react-hooks/exhaustive-deps -- recompute only when structure changes
  const positions = useMemo(() => layoutGraph(view), [structureKey])

  const nodes = useMemo<TraceFlowNode[]>(
    () =>
      view.nodes.map((n) => ({
        id: n.id,
        type: 'trace',
        position: positions.get(n.id) ?? { x: 0, y: 0 },
        data: { node: n },
        selected: n.id === selectedNodeId,
        draggable: false,
        connectable: false,
        ariaLabel: `${n.label}, ${STATUS_STYLE[n.status].label}`,
      })),
    [view, positions, selectedNodeId],
  )

  const edges = useMemo<TraceFlowEdge[]>(
    () =>
      view.edges.map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        type: 'trace',
        data: { edge: e },
        selectable: false,
        markerEnd: { type: MarkerType.ArrowClosed, width: 14, height: 14 },
      })),
    [view],
  )

  // Click and keyboard (Enter/Space on a focused node) both arrive as select changes.
  const onNodesChange = useCallback(
    (changes: NodeChangeset<TraceFlowNode>) => {
      const picked = changes.getByType('select').find((c) => c.selected)
      if (picked) selectNode(picked.id)
    },
    [selectNode],
  )

  return (
    <section aria-label="Dependency graph" className="rounded-lg border bg-card">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-2">
        <h2 className="text-sm font-semibold">Cascading impact</h2>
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
      <div style={{ height }} className="relative">
        {view.nodes.length === 0 ? (
          <p className="flex h-full items-center justify-center text-sm text-muted-foreground">
            No affected nodes in this view.
          </p>
        ) : (
          <ReactFlow<TraceFlowNode, TraceFlowEdge>
            key={`${scenario?.summary.scenario_id ?? 'base'}:${affectedOnly}`}
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            edgeTypes={edgeTypes}
            onNodesChange={onNodesChange}
            onPaneClick={() => selectNode(null)}
            nodesDraggable={false}
            nodesConnectable={false}
            fitView
            fitViewOptions={{ padding: 0.12 }}
            minZoom={0.3}
            maxZoom={1.75}
          >
            <Background gap={24} size={1} color="var(--trace-border)" />
            <Controls showInteractive={false} position="bottom-right" />
          </ReactFlow>
        )}
      </div>
    </section>
  )
}
