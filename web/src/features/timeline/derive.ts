/**
 * Temporal replay (VIS-03): what the network looked like at simulation minute `t`.
 *
 * Status comes only from the scenario's own computed data — events (`t`, `type`), leg timings
 * and shipment outcomes. Nothing is animated or invented: before an outcome's evidence time
 * the node shows its pre-outcome state, from it onward the scenario's final status.
 */
import type { NodeStatus, ScenarioDetail, SimulationEvent } from '@/features/graph/types'

/** Events in replay order: by simulation time, then stable id. */
export function sortEvents(events: readonly SimulationEvent[]): SimulationEvent[] {
  return [...events].sort((a, b) => a.t - b.t || a.id.localeCompare(b.id, 'en', { numeric: true }))
}

/** [first, last] event time, or null if there are no events. */
export function eventRange(events: readonly SimulationEvent[]): [number, number] | null {
  if (events.length === 0) return null
  const ts = events.map((e) => e.t)
  return [Math.min(...ts), Math.max(...ts)]
}

const firstAt = (events: readonly SimulationEvent[], entityId: string, types: readonly string[]) =>
  events.find((e) => e.entity_id === entityId && types.includes(e.type))?.t

/**
 * Status of every overlay node (and every timed leg / shipment) at minute `t`.
 * Nodes not returned keep their final overlay status.
 */
export function statusAt(scenario: ScenarioDetail, t: number): Map<string, NodeStatus> {
  const events = sortEvents(scenario.result.events)
  const finalStatus = new Map(scenario.node_overlay.map((o) => [o.node_id, o.status]))
  const out = new Map<string, NodeStatus>()
  const final = (id: string): NodeStatus => finalStatus.get(id) ?? 'NORMAL'

  // Root incident: vehicle is ROOT from the incident event onward.
  for (const e of events) {
    if (e.type === 'INCIDENT_APPLIED') out.set(e.entity_id, e.t <= t ? final(e.entity_id) : 'NORMAL')
  }

  // Legs: before planned loading -> NORMAL; waiting past the plan -> DELAYED; once loading
  // actually starts -> scenario final status. Cancellation from its event time.
  for (const lt of scenario.result.leg_timings) {
    const legFinal: NodeStatus =
      finalStatus.get(lt.leg_id) ??
      (lt.status === 'CANCELLED' ? 'CANCELLED' : lt.status === 'DELAYED' ? 'DELAYED' : 'NORMAL')
    const cancelledAt = firstAt(events, lt.leg_id, ['LEG_CANCELLED'])
    if (cancelledAt !== undefined || lt.load_start === null || lt.load_start === undefined) {
      const at = cancelledAt ?? lt.planned_load_start
      out.set(lt.leg_id, t >= at ? legFinal : 'NORMAL')
      continue
    }
    if (t < lt.planned_load_start) out.set(lt.leg_id, 'NORMAL')
    else if (t < lt.load_start) out.set(lt.leg_id, 'DELAYED')
    else out.set(lt.leg_id, legFinal)
  }

  // Shipments: unresolved (NORMAL) until delivered / missed / unfulfilled.
  for (const so of scenario.result.shipment_outcomes) {
    let resolvedAt: number | undefined
    if (so.status === 'UNFULFILLED') {
      resolvedAt = firstAt(events, so.shipment_id, ['CONNECTION_MISSED', 'SHIPMENT_UNFULFILLED'])
    } else {
      resolvedAt = so.delivered_at ?? undefined
    }
    const resolvedStatus: NodeStatus =
      finalStatus.get(so.shipment_id) ??
      (so.status === 'UNFULFILLED' ? 'MISSED' : so.status === 'DELIVERED_LATE' ? 'DELAYED' : 'NORMAL')
    out.set(so.shipment_id, resolvedAt !== undefined && t >= resolvedAt ? resolvedStatus : 'NORMAL')
  }

  return out
}
