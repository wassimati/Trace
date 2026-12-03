import type { RunEvent } from './types'

/**
 * Merges a page of run events into what is already known, de-duplicating on (run_id, seq)
 * and keeping seq order. Safe for overlapping polls and SSE replays after reconnect.
 */
export function mergeEvents(known: readonly RunEvent[], incoming: readonly RunEvent[]): RunEvent[] {
  const byKey = new Map<string, RunEvent>()
  for (const e of known) byKey.set(`${e.run_id}:${e.seq}`, e)
  for (const e of incoming) {
    const key = `${e.run_id}:${e.seq}`
    if (!byKey.has(key)) byKey.set(key, e)
  }
  return [...byKey.values()].sort((a, b) => a.seq - b.seq)
}

/** The `after_seq` to send on the next poll. */
export function lastSeq(events: readonly RunEvent[]): number {
  return events.reduce((max, e) => Math.max(max, e.seq), 0)
}
