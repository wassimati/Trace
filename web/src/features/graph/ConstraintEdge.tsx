import {
  BaseEdge,
  EdgeLabelRenderer,
  getBezierPath,
  type Edge,
  type EdgeProps,
} from '@xyflow/react'
import { formatDelay } from '@/features/timeline/time'
import { cn } from '@/ui/utils'
import { constraintLabels } from './constraints'
import type { ViewEdge } from './overlay'

/** `faded`: the edge is background (not part of the chain reaction) and is dimmed. */
export type TraceFlowEdge = Edge<{ edge: ViewEdge; faded?: boolean }, 'trace'>

const STROKE: Record<ViewEdge['kind'], { color: string; dash?: string; width: number }> = {
  DEPENDENCY: { color: 'var(--trace-text-muted)', width: 1.75 },
  AFFECTS: { color: 'var(--trace-danger)', width: 1.75 },
  ASSIGNMENT: { color: 'var(--trace-border)', width: 1.25 },
  CARRIES: { color: 'var(--trace-border)', dash: '3 3', width: 1.25 },
}

/** Every constraint of a DEPENDENCY edge, one line each — never collapsed. */
export function ConstraintList({ edge }: { edge: ViewEdge }) {
  const labels = constraintLabels(edge.constraints ?? [])
  if (labels.length === 0) return null
  const flags = [
    edge.active_delay_min > 0 ? `delay ${formatDelay(edge.active_delay_min)}` : null,
    edge.binding ? 'binding' : null,
    edge.added ? 'scenario only' : null,
  ].filter((f): f is string => f !== null)
  return (
    <ul
      data-testid={`edge-constraints-${edge.id}`}
      className={cn(
        'rounded border bg-card px-1.5 py-0.5 font-mono text-[10px] leading-4 shadow-none',
        edge.binding ? 'border-warning text-warning' : 'text-muted-foreground',
        edge.added && 'border-dashed border-info text-info',
      )}
    >
      {labels.map((l) => (
        <li key={l}>{l}</li>
      ))}
      {flags.length > 0 && <li>{flags.join(' · ')}</li>}
    </ul>
  )
}

export function ConstraintEdge(props: EdgeProps<TraceFlowEdge>) {
  const { id, sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, data, markerEnd } =
    props
  const edge = data?.edge
  const [path, labelX, labelY] = getBezierPath({
    sourceX,
    sourceY,
    sourcePosition,
    targetX,
    targetY,
    targetPosition,
  })
  if (!edge) return <BaseEdge id={id} path={path} />
  const s = STROKE[edge.kind]
  const color = edge.added ? 'var(--trace-info)' : edge.binding ? 'var(--trace-warning)' : s.color
  const opacity = data.faded ? 0.35 : 1
  return (
    <>
      <BaseEdge
        id={id}
        path={path}
        markerEnd={markerEnd}
        style={{
          stroke: color,
          strokeWidth: edge.binding ? s.width + 1 : s.width,
          strokeDasharray: edge.added ? '6 4' : s.dash,
          opacity,
        }}
      />
      {edge.kind === 'DEPENDENCY' && (
        <EdgeLabelRenderer>
          <div
            className="nodrag nopan pointer-events-auto absolute"
            style={{ zIndex: 10, opacity, transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)` }}
          >
            <ConstraintList edge={edge} />
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  )
}
