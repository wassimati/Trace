import type { Incident } from '@/api/types'

/**
 * The demo incident, structured: T-07 breaks down at 08:20 (minute 500), repair 90 min. Same
 * values as the demo text and as docs/contracts/examples/create_run_structured.json.
 */
export const DEMO_INCIDENT: Incident = {
  id: 'INC-T07',
  type: 'VEHICLE_BREAKDOWN',
  target_vehicle_id: 'T-07',
  at: 500,
  repair_min: 90,
  decision_time: 500,
  source_text: null,
}

/** Route state that opens the Incident form with the demo incident loaded (and Hybrid selected). */
export const DEMO_STATE = { demo: true } as const

export function isDemoState(state: unknown): boolean {
  return typeof state === 'object' && state !== null && (state as { demo?: unknown }).demo === true
}

/** Simulation time: integer minutes from 00:00 of the operating day (docs/engine-spec.md). */
export function formatSimTime(minutes: number): string {
  const h = Math.floor(minutes / 60)
  const m = minutes % 60
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`
}

/** Route state that opens step 1 ready for the user's own words (the tour's "Skip" lands here). */
export const WRITE_STATE = { write: true } as const

export function isWriteState(state: unknown): boolean {
  return typeof state === 'object' && state !== null && (state as { write?: unknown }).write === true
}
