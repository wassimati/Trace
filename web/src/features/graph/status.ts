/**
 * Node status presentation. Colour is never the only signal: every status also has a text
 * label, an icon and (for CANCELLED) a dashed border. Colours are TRACE semantic tokens.
 */
import {
  Ban,
  Circle,
  CircleCheck,
  CircleX,
  Clock,
  OctagonExclamationPoint,
  TriangleExclamationPoint,
  type LucideIcon,
} from 'lucide-react'
import type { NodeStatus } from './types'

export interface StatusStyle {
  label: string
  icon: LucideIcon
  /** Classes for the node card frame. */
  frame: string
  /** Classes for the status text/icon. */
  text: string
}

export const STATUS_STYLE: Record<NodeStatus, StatusStyle> = {
  NORMAL: { label: 'Normal', icon: Circle, frame: 'border-border bg-card', text: 'text-muted-foreground' },
  ROOT: { label: 'Root cause', icon: OctagonExclamationPoint, frame: 'border-danger bg-danger-soft', text: 'text-danger' },
  AT_RISK: { label: 'At risk', icon: TriangleExclamationPoint, frame: 'border-warning bg-warning-soft', text: 'text-warning' },
  DELAYED: { label: 'Delayed', icon: Clock, frame: 'border-warning bg-warning-soft', text: 'text-warning' },
  MISSED: { label: 'Missed', icon: CircleX, frame: 'border-danger bg-danger-soft', text: 'text-danger' },
  CANCELLED: { label: 'Cancelled', icon: Ban, frame: 'border-dashed border-neutral-status bg-card', text: 'text-neutral-status' },
  RECOVERED: { label: 'Recovered', icon: CircleCheck, frame: 'border-success bg-success-soft', text: 'text-success' },
}

/** Statuses that count as "affected" for the affected-only filter. */
export function isAffected(status: NodeStatus): boolean {
  return status !== 'NORMAL'
}
