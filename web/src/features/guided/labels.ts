/**
 * Plain-language labels for the guided view, built from the world (GET /api/world).
 * Rule: a raw id (T-07, L-30, SH-21) is never shown alone; it always comes with what it is
 * ("Truck T-07"), and the detail line says the rest in words. Nothing here is invented: every
 * word comes from the world data (types, places, times, priority, customer).
 */
import { useQuery } from '@tanstack/react-query'
import { getWorld } from '@/api/client'
import type { World, WorldGraph } from '@/api/types'
import { formatSimTime } from '@/features/overview/demo'

export type EntityKind = 'truck' | 'route' | 'shipment' | 'place' | 'driver' | 'unknown'

export interface EntityLabel {
  kind: EntityKind
  id: string
  /** "Truck T-07" */
  title: string
  /** "Refrigerated · North Hub" */
  detail?: string
}

type Vehicle = World['vehicles'][number]
type Leg = World['legs'][number]
type Shipment = World['shipments'][number]

export interface WorldIndex {
  world: World
  placeName: (id: string) => string
  truck: (id: string) => Vehicle | undefined
  route: (id: string) => Leg | undefined
  shipment: (id: string) => Shipment | undefined
}

export function indexWorld(world: World): WorldIndex {
  const places = new Map(world.locations.map((l) => [l.id, l.name]))
  const trucks = new Map(world.vehicles.map((v) => [v.id, v]))
  const routes = new Map(world.legs.map((l) => [l.id, l]))
  const shipments = new Map(world.shipments.map((s) => [s.id, s]))
  return {
    world,
    placeName: (id) => places.get(id) ?? id,
    truck: (id) => trucks.get(id),
    route: (id) => routes.get(id),
    shipment: (id) => shipments.get(id),
  }
}

export const truckType = (v: Vehicle) => (v.type === 'REEFER' ? 'refrigerated' : 'dry')

/** "Cold shipment" / "Dry shipment" plus priority and customer, in words. */
function shipmentWords(s: Shipment): string[] {
  return [
    s.requires_reefer ? 'cold' : 'dry',
    s.priority === 'CRITICAL' ? 'critical' : undefined,
    s.customer ? `for ${s.customer.replace(/\s*\(synthetic\)\s*$/i, '')}` : `${s.pallets} pallets`,
  ].filter((w): w is string => Boolean(w))
}

/** What an id refers to, from its prefix and the world. Unknown ids keep their id as the title. */
export function labelFor(id: string, w: WorldIndex | undefined): EntityLabel {
  const truck = w?.truck(id)
  if (truck) return { kind: 'truck', id, title: `Truck ${id}`, detail: `${cap(truckType(truck))} · ${w!.placeName(truck.location)}` }
  const route = w?.route(id)
  if (route) {
    return {
      kind: 'route',
      id,
      title: `Route ${id}`,
      detail: `${w!.placeName(route.origin)} → ${w!.placeName(route.destination)} · departs ${formatSimTime(route.planned_dep)}`,
    }
  }
  const shipment = w?.shipment(id)
  if (shipment) {
    return {
      kind: 'shipment',
      id,
      title: `Shipment ${id}`,
      detail: `${cap(shipmentWords(shipment).join(', '))} · due ${formatSimTime(shipment.deadline)}`,
    }
  }
  if (/^T-\d+$/.test(id)) return { kind: 'truck', id, title: `Truck ${id}` }
  if (/^L-\d+$/.test(id)) return { kind: 'route', id, title: `Route ${id}` }
  if (/^SH-\d+$/.test(id)) return { kind: 'shipment', id, title: `Shipment ${id}` }
  if (/^D-\d+$/.test(id)) return { kind: 'driver', id, title: `Driver ${id}` }
  return { kind: 'unknown', id, title: id }
}

/** Short words for inside a sentence: "truck T-05 (dry)", "route L-30 (South Hub → East Clinic)". */
export function inSentence(id: string, w: WorldIndex | undefined): string {
  const truck = w?.truck(id)
  if (truck) return `truck ${id} (${truckType(truck)})`
  const route = w?.route(id)
  if (route) return `route ${id} (${w!.placeName(route.origin)} → ${w!.placeName(route.destination)})`
  const shipment = w?.shipment(id)
  if (shipment) return `shipment ${id} (${shipmentWords(shipment).join(', ')})`
  return labelFor(id, w).title.replace(/^\w/, (c) => c.toLowerCase())
}

/** Replaces bare ids in engine text with labelled ones: "T-05 is DRY" → "truck T-05 (dry) is DRY". */
export function labelIdsIn(text: string, w: WorldIndex | undefined): string {
  return text.replace(/\b(?:SH|T|L|D)-\d+\b/g, (id) => inSentence(id, w))
}

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

/** The session's world, cached for the whole visit (it does not change during a session). */
export function useWorld() {
  const query = useQuery({ queryKey: ['world'], queryFn: getWorld, retry: false, staleTime: Infinity })
  return { ...query, index: query.data ? indexWorld(query.data) : undefined }
}

/** Fleet summary from real counts: trucks by type, routes, shipments (critical), sites. */
export function fleetSummary(world: World) {
  const refrigerated = world.vehicles.filter((v) => v.type === 'REEFER').length
  return {
    trucks: world.vehicles.length,
    refrigerated,
    dry: world.vehicles.length - refrigerated,
    routes: world.legs.length,
    shipments: world.shipments.length,
    critical: world.shipments.filter((s) => s.priority === 'CRITICAL').length,
    sites: world.locations.length,
  }
}

/** Node labels in words for Aya 2's graph: same graph data, readable labels. */
export function plainGraph(graph: WorldGraph, w: WorldIndex | undefined): WorldGraph {
  return {
    ...graph,
    nodes: graph.nodes.map((n) => {
      const l = labelFor(n.id, w)
      // First part of the detail: "South Hub → East Clinic", "refrigerated", "cold, critical, for East Clinic".
      const first = l.detail?.split(' · ')[0]
      const short = first && l.kind !== 'route' ? first.charAt(0).toLowerCase() + first.slice(1) : first
      return { ...n, label: short ? `${l.title} · ${short}` : l.title }
    }),
  }
}
