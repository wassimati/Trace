/**
 * Causal inspector model (VIS-04). Pure: everything comes from the scenario's SimulationResult.
 */
import type {
  LegTiming,
  ScenarioDetail,
  ShipmentOutcome,
  SimulationEvent,
} from '@/features/graph/types'

export interface CausalChain {
  /** Ordered root -> outcome. */
  events: SimulationEvent[]
  /** Engine summary when the chain is an explicit CausalPath; null when walked from causes. */
  summary: string | null
  /** Evidence ids referenced by the path but absent from the event list (shown, not hidden). */
  missingIds: string[]
}

export interface Inspection {
  leg: LegTiming | null
  shipment: ShipmentOutcome | null
  chain: CausalChain
}

/**
 * Explicit CausalPath for the entity if the engine produced one; otherwise follow
 * `cause_event_id` back from the entity's outcome / timing / latest event.
 */
export function causalChain(scenario: ScenarioDetail, entityId: string): CausalChain {
  const result = scenario.result
  const events = new Map(result.events.map((e) => [e.id, e]))

  const path = result.causal_paths.find((p) => p.target_entity_id === entityId)
  if (path) {
    return {
      events: path.event_ids.flatMap((id) => events.get(id) ?? []),
      summary: path.summary,
      missingIds: path.event_ids.filter((id) => !events.has(id)),
    }
  }

  const outcome = result.shipment_outcomes.find((o) => o.shipment_id === entityId)
  const timing = result.leg_timings.find((l) => l.leg_id === entityId)
  const own = result.events.filter((e) => e.entity_id === entityId)
  const startId =
    outcome?.cause_event_id ?? timing?.cause_event_id ?? own[own.length - 1]?.id ?? null

  const chain: SimulationEvent[] = []
  const missingIds: string[] = []
  const seen = new Set<string>()
  let id = startId
  while (id && !seen.has(id)) {
    seen.add(id)
    const e = events.get(id)
    if (!e) {
      missingIds.push(id)
      break
    }
    chain.push(e)
    id = e.cause_event_id ?? null
  }
  return { events: chain.reverse(), summary: null, missingIds }
}

export function inspect(scenario: ScenarioDetail, entityId: string): Inspection {
  return {
    leg: scenario.result.leg_timings.find((l) => l.leg_id === entityId) ?? null,
    shipment: scenario.result.shipment_outcomes.find((o) => o.shipment_id === entityId) ?? null,
    chain: causalChain(scenario, entityId),
  }
}

const EVENT_LABEL: Record<SimulationEvent['type'], string> = {
  INCIDENT_APPLIED: 'Incident applied',
  ACTION_APPLIED: 'Action applied',
  VEHICLE_AVAILABLE: 'Vehicle available',
  DEADHEAD_STARTED: 'Deadhead started',
  LEG_LOADING_STARTED: 'Loading started',
  LEG_DEPARTED: 'Departed',
  LEG_ARRIVED: 'Arrived',
  LEG_UNLOADED: 'Unloaded',
  LEG_CANCELLED: 'Leg cancelled',
  TRANSFER_READY: 'Transfer ready',
  CONNECTION_MISSED: 'Connection missed',
  SHIPMENT_DELIVERED: 'Delivered',
  SHIPMENT_UNFULFILLED: 'Unfulfilled',
}

export function eventLabel(type: SimulationEvent['type']): string {
  return EVENT_LABEL[type]
}
