import { Handle, Position, type Node, type NodeProps } from '@xyflow/react'
import { Package, Route, Siren, Truck, type LucideIcon } from 'lucide-react'
import { formatDelay, formatMinutes } from '@/features/timeline/time'
import { cn } from '@/ui/utils'
import { NODE_HEIGHT, NODE_WIDTH } from './layout'
import type { ViewNode } from './overlay'
import { STATUS_STYLE } from './status'
import type { GraphNodeKind } from './types'

export type TraceFlowNode = Node<{ node: ViewNode }, 'trace'>

const KIND_ICON: Record<GraphNodeKind, LucideIcon> = {
  INCIDENT: Siren,
  VEHICLE: Truck,
  LEG: Route,
  SHIPMENT: Package,
}

/** Presentational card, also used outside React Flow (tests, legends). */
export function NodeCardBody({ node, selected }: { node: ViewNode; selected: boolean }) {
  const style = STATUS_STYLE[node.status]
  const KindIcon = KIND_ICON[node.kind]
  const StatusIcon = style.icon
  const timed = node.planned_start != null && node.planned_end != null
  const hasActual = node.actual_start != null && node.actual_end != null
  // Simulated times differ from the plan: show actual as primary, planned as secondary.
  const shifted =
    hasActual && timed && (node.actual_start !== node.planned_start || node.actual_end !== node.planned_end)
  return (
    <div
      data-testid={`graph-node-${node.id}`}
      data-status={node.status}
      style={{ width: NODE_WIDTH, height: NODE_HEIGHT }}
      className={cn(
        'flex flex-col justify-between rounded-md border px-3 py-2 text-left',
        style.frame,
        node.added && 'border-dashed',
        selected && 'ring-2 ring-primary ring-offset-1',
      )}
    >
      <div className="flex items-center gap-2">
        <KindIcon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
        <span className="truncate text-sm font-medium">{node.label}</span>
      </div>
      <div className="flex items-center justify-between gap-2 text-xs">
        <span className={cn('flex items-center gap-1 font-medium', style.text)}>
          <StatusIcon className="size-3.5" aria-hidden />
          {style.label}
          {node.delay_min > 0 && <span className="font-mono">{formatDelay(node.delay_min)}</span>}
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
      <NodeCardBody node={data.node} selected={selected} />
      <Handle type="source" position={Position.Right} className="!size-1.5 !border-0 !bg-border" />
    </>
  )
}
