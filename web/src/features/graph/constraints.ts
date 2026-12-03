/**
 * Human-readable labels for typed leg -> leg dependency constraints.
 * A DEPENDENCY edge can hold several simultaneous constraints (vehicle + driver + transfer);
 * every one is rendered — they are never collapsed into a single type.
 */
import type { DependencyConstraint } from './types'

const TYPE_LABEL: Record<DependencyConstraint['type'], string> = {
  VEHICLE_SEQUENCE: 'Vehicle',
  DRIVER_SEQUENCE: 'Driver',
  TRANSFER: 'Transfer',
}

export function constraintLabel(c: DependencyConstraint): string {
  const subject = c.type === 'TRANSFER' ? c.shipment_id : c.resource_id
  return [TYPE_LABEL[c.type], subject, `${c.gap_min}m`].filter(Boolean).join(' · ')
}

/** Stable order (type, subject) so the same edge always renders identically. */
export function constraintLabels(constraints: readonly DependencyConstraint[]): string[] {
  return [...constraints]
    .sort(
      (a, b) =>
        a.type.localeCompare(b.type) ||
        (a.shipment_id ?? a.resource_id ?? '').localeCompare(b.shipment_id ?? b.resource_id ?? ''),
    )
    .map(constraintLabel)
}
