/**
 * "Play the day": automatic replay, one domino at a time.
 *
 * Playback moves the shared time cursor from one event time to the next, so graph, inspector
 * and evidence all follow. It only visits times where the engine recorded an event: quiet
 * hours are skipped and nothing between events is interpolated or invented.
 */
import type { SimulationEvent } from '@/features/graph/types'

/** How long each step stays on screen (wall-clock ms). */
export const STEP_MS = 1200
/** Playback opens this many simulation minutes before the first event: the calm before. */
export const LEAD_IN_MIN = 5

/** Times playback stops at: a lead-in before the first event, then every distinct event time. */
export function playbackStops(events: readonly Pick<SimulationEvent, 't'>[]): number[] {
  const times = [...new Set(events.map((e) => e.t))].sort((a, b) => a - b)
  const first = times[0]
  if (first === undefined) return []
  return [Math.max(0, first - LEAD_IN_MIN), ...times]
}

/**
 * Where playback goes next from `cursor` (null = final state). From the final state it
 * restarts at the beginning; after the last stop it returns null (the end of the day).
 */
export function nextStop(stops: readonly number[], cursor: number | null): number | null {
  if (cursor === null) return stops[0] ?? null
  return stops.find((t) => t > cursor) ?? null
}
