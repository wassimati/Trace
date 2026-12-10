import { Handle, Position, type Node, type NodeProps } from '@xyflow/react'
import { formatDelay, formatMinutes } from '@/features/timeline/time'
import { cn } from '@/ui/utils'
import './graph.css'
import { KIND_ICON, plainLabel } from './kinds'
import { NODE_HEIGHT, NODE_WIDTH } from './layout'
import type { ViewNode } from './overlay'
import { STATUS_STYLE } from './status'
import type { ChainRole } from './story'

export type TraceFlowNode = Node<
  { node: ViewNode; role?: ChainRole; faded?: boolean; justChanged?: boolean },
  'trace'
>

/**
 * Presentational card, also used outside React Flow (tests, legends).
 * `role` marks where the chain reaction started; `faded` dims background nodes so the chain
 * stands out (they stay readable and clickable).
 */
export function NodeCardBody({
  node,
  selected,
  role,
  faded = false,
  justChanged = false,
}: {
  node: ViewNode
  selected: boolean
  role?: ChainRole
  faded?: boolean
  /** Status changed at this replay step: flash once (static outline with reduced motion). */
  justChanged?: boolean
}) {
  const style = STATUS_STYLE[node.status]
  const KindIcon = KIND_ICON[node.kind]
  const StatusIcon = style.icon
  const label = plainLabel(node)
  const timed = node.planned_start != null && node.planned_end != null
  const hasActual = node.actual_start != null && node.actual_end != null
  // Simulated times differ from the plan: show actual as primary, planned as secondary.
  const shifted =
    hasActual && timed && (node.actual_start !== node.planned_start || node.actual_end !== node.planned_end)
  return (
    <div
      data-testid={`graph-node-${node.id}`}
      data-status={node.status}
      data-role={role}
      data-just-changed={justChanged || undefined}
      title={`${label} · ${style.label}`}
      style={{ width: NODE_WIDTH, height: NODE_HEIGHT }}
      className={cn(
        'relative flex flex-col justify-between rounded-md border px-3 py-2 text-left transition-opacity',
        style.frame,
        node.added && 'border-dashed',
        role === 'root' && 'border-2 shadow-md',
        faded && !selected && 'opacity-50',
        justChanged && 'trace-flash',
        selected && 'ring-2 ring-primary ring-offset-1',
      )}
    >
      {role === 'root' && (
        // Sits above the card so the fixed card size (and the layout) does not change.
        <span className="absolute -top-3 left-2 rounded-full bg-danger px-2 py-px text-[10px] font-semibold tracking-wide text-white uppercase shadow-sm">
          Started here
        </span>
      )}
      <div className="flex items-start gap-2">
        <KindIcon className="mt-px size-4 shrink-0 text-muted-foreground" aria-hidden />
        <span className="line-clamp-2 text-[13px] leading-tight font-medium" data-testid={`node-label-${node.id}`}>
          {label}
        </span>
      </div>
      <div className="flex items-center justify-between gap-2 text-xs">
        <span className={cn('flex items-center gap-1 font-medium', style.text)}>
          <StatusIcon className="size-3.5" aria-hidden />
          {style.label}
          {/* During replay a box can be NORMAL before its delay happens: no spoiler. */}
          {node.delay_min > 0 && node.status !== 'NORMAL' && (
            <span className="font-mono">{formatDelay(node.delay_min)}</span>
          )}
        </span>
        {shifted ? (
          <span className="font-mono font-medium text-foreground" data-testid={`node-actual-${node.id}`}>
            {formatMinutes(node.actual_start)}–{formatMinutes(node.actual_end)}
          </span>
        ) : timed ? (
          <span className="font-mono text-muted-foreground" data-testid={`node-planned-${node.id}`}>
            {formatMinutes(node.planned_start)}–{formatMinutes(node.planned_end)}
          </span>
        ) : node.added ? (
          <span className="text-info">scenario only</span>
        ) : null}
      </div>
      {shifted && (
        <div
          className="text-right font-mono text-[10px] leading-3 text-muted-foreground"
          data-testid={`node-planned-${node.id}`}
        >
          planned {formatMinutes(node.planned_start)}–{formatMinutes(node.planned_end)}
        </div>
      )}
    </div>
  )
}

export function GraphNodeCard({ data, selected }: NodeProps<TraceFlowNode>) {
  return (
    <>
      <Handle type="target" position={Position.Left} className="!size-1.5 !border-0 !bg-border" />
      <NodeCardBody
        node={data.node}
        selected={selected}
        role={data.role}
        faded={data.faded}
        justChanged={data.justChanged}
      />
      <Handle type="source" position={Position.Right} className="!size-1.5 !border-0 !bg-border" />
    </>
  )
}
