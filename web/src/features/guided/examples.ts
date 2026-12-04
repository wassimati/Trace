import type { Incident } from '@/api/types'
import { DEMO_INCIDENT, formatSimTime } from '@/features/overview/demo'
import { truckType, type WorldIndex } from './labels'

/** A truck breakdown: the only incident type the engine models (VEHICLE_BREAKDOWN). */
export interface Breakdown {
  truckId: string
  /** Minutes from 00:00. */
  at: number
  repairMin: number
}

export const toIncident = (b: Breakdown): Incident => ({
  id: `INC-${b.truckId}-${b.at}`,
  type: 'VEHICLE_BREAKDOWN',
  target_vehicle_id: b.truckId,
  at: b.at,
  repair_min: b.repairMin,
  decision_time: b.at,
  source_text: null,
})

/** The Overview's demo breakdown (T-07 at 08:20, repair 90 min) as form values. */
export const DEMO_BREAKDOWN: Breakdown = {
  truckId: DEMO_INCIDENT.target_vehicle_id,
  at: DEMO_INCIDENT.at,
  repairMin: DEMO_INCIDENT.repair_min ?? 90,
}

/**
 * "Try another incident": breakdowns chosen because the live engine tells a different story for
 * each (checked against the engine on 2026-12-04): a fix wins, waiting is best, nothing affected.
 * The texts describe the situation only; the outcome always comes from the run.
 */
export const OTHER_EXAMPLES: { breakdown: Breakdown; title: string }[] = [
  { breakdown: { truckId: 'T-09', at: 650, repairMin: 120 }, title: 'A truck at South Hub breaks down before the clinic run' },
  { breakdown: { truckId: 'T-02', at: 600, repairMin: 180 }, title: 'A long repair on the truck for the afternoon clinic run' },
  { breakdown: { truckId: 'T-03', at: 500, repairMin: 90 }, title: 'A truck with no cargo today breaks down' },
]

/** "2 h", "90 min", "1 h 30 min" */
export function formatDuration(min: number): string {
  if (min < 60) return `${min} min`
  const h = Math.floor(min / 60)
  const m = min % 60
  return m ? `${h} h ${m} min` : `${h} h`
}

/** The breakdown in one sentence. A run's incident may have no repair time (repair_min null: unknown). */
export function breakdownSentence(b: Omit<Breakdown, 'repairMin'> & { repairMin: number | null }, w: WorldIndex | undefined): string {
  const truck = w?.truck(b.truckId)
  const about = truck ? ` (${truckType(truck)}, at ${w!.placeName(truck.location)})` : ''
  const repair = b.repairMin == null ? 'the repair time is unknown' : `the repair takes ${formatDuration(b.repairMin)}`
  return `Truck ${b.truckId}${about} breaks down at ${formatSimTime(b.at)}; ${repair}.`
}
