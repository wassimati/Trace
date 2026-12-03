/** Route state that opens New incident with the demo incident loaded (and Hybrid selected). */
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
