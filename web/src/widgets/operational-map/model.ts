import type { LngLat, MapLegendItem, MapLineSpec, MapMarkerSpec, MapTone } from '@/ui/map'

/**
 * Domain -> map adapter for the operational map (pure; tested in model.test.ts).
 * Honesty rules (docs/design/map-architecture.md):
 *  - a site is drawn only where its record has a `location` (D-95); no position is invented;
 *  - a truck is drawn at its HOME SITE (planned base), never as a live GPS position;
 *  - lines are straight connections between sites (lanes, planned trips), not road geometry.
 */
type Data = Record<string, unknown>
export interface RecordLike {
  id: string
  data: unknown
}

const str = (d: Data, k: string) => (typeof d[k] === 'string' ? (d[k] as string) : '')
const num = (d: Data, k: string) => (typeof d[k] === 'number' ? (d[k] as number) : null)

export function positionOf(record: RecordLike): LngLat | null {
  const loc = (record.data as Data)?.location as { lat?: unknown; lon?: unknown } | null | undefined
  if (!loc || typeof loc.lat !== 'number' || typeof loc.lon !== 'number') return null
  if (!Number.isFinite(loc.lat) || !Number.isFinite(loc.lon) || Math.abs(loc.lat) > 90 || Math.abs(loc.lon) > 180) return null
  return [loc.lon, loc.lat]
}

export type VehicleState = 'incident' | 'planned' | 'idle'

export const VEHICLE_STATE: Record<VehicleState, { label: string; tone: MapTone }> = {
  planned: { label: 'Trips planned', tone: 'primary' },
  idle: { label: 'No trip planned', tone: 'neutral' },
  incident: { label: 'Incident reported', tone: 'danger' },
}

export interface MapEntity {
  id: string
  kind: 'site' | 'vehicle'
  title: string
  subtitle: string
  /** Rows for the popup / detail list: label -> value (plain text). */
  facts: [string, string][]
  state?: VehicleState
  located: boolean
}

export interface OperationalMapModel {
  markers: MapMarkerSpec[]
  lines: MapLineSpec[]
  legend: MapLegendItem[]
  entities: MapEntity[]
  /** Sites that have a position / all sites. */
  locatedSites: number
  totalSites: number
}

export interface MapInput {
  sites: RecordLike[]
  lanes: RecordLike[]
  vehicles: RecordLike[]
  legs: RecordLike[]
  /** Vehicle ids that are the subject of a reported incident. */
  incidentVehicles?: ReadonlySet<string>
  /** Highlight the planned trips of this vehicle. */
  selectedVehicle?: string | null
}

/** Pixel offsets around a site for the trucks based there (a ring above and beside the pill). */
export function ringOffsets(n: number, radius = 62): [number, number][] {
  if (n === 0) return []
  const start = n === 1 ? -90 : -160
  const span = n === 1 ? 0 : 140
  return Array.from({ length: n }, (_, i) => {
    const a = ((start + (n === 1 ? 0 : (span * i) / (n - 1))) * Math.PI) / 180
    return [Math.round(Math.cos(a) * radius), Math.round(Math.sin(a) * radius) - 6] as [number, number]
  })
}

export function buildOperationalMap({ sites, lanes, vehicles, legs, incidentVehicles = new Set(), selectedVehicle }: MapInput): OperationalMapModel {
  const pos = new Map<string, LngLat>()
  const siteName = new Map<string, string>()
  for (const s of sites) {
    siteName.set(s.id, str(s.data as Data, 'name') || s.id)
    const p = positionOf(s)
    if (p) pos.set(s.id, p)
  }
  const name = (id: string) => siteName.get(id) ?? id

  const tripsOf = new Map<string, RecordLike[]>()
  for (const l of legs) {
    const v = str(l.data as Data, 'vehicle_id')
    if (v) tripsOf.set(v, [...(tripsOf.get(v) ?? []), l])
  }
  const stateOf = (id: string): VehicleState => (incidentVehicles.has(id) ? 'incident' : tripsOf.get(id)?.length ? 'planned' : 'idle')

  const markers: MapMarkerSpec[] = []
  const entities: MapEntity[] = []

  for (const s of [...sites].sort((a, b) => a.id.localeCompare(b.id))) {
    const d = s.data as Data
    const kind = str(d, 'kind')
    const based = vehicles.filter((v) => str(v.data as Data, 'site_id') === s.id).length
    const p = pos.get(s.id)
    const kindLabel = kind === 'HUB' ? 'hub' : kind === 'CUSTOMER' ? 'customer site' : kind.toLowerCase() || 'site'
    entities.push({
      id: s.id,
      kind: 'site',
      title: name(s.id),
      subtitle: `${s.id} · ${kindLabel}`,
      facts: [
        ['Trucks based here', String(based)],
        ['Position', p ? `${p[1].toFixed(4)}, ${p[0].toFixed(4)}` : 'not recorded'],
      ],
      located: Boolean(p),
    })
    if (p)
      markers.push({
        id: s.id,
        label: name(s.id),
        position: p,
        shape: 'site',
        tone: 'neutral',
        icon: kind === 'HUB' ? 'hub' : 'pin',
        group: 'sites',
        description: `${name(s.id)} (${kindLabel}), ${based} ${based === 1 ? 'truck' : 'trucks'} based here`,
      })
  }

  const bySite = new Map<string, RecordLike[]>()
  for (const v of [...vehicles].sort((a, b) => a.id.localeCompare(b.id))) {
    const site = str(v.data as Data, 'site_id')
    bySite.set(site, [...(bySite.get(site) ?? []), v])
  }
  for (const [site, list] of bySite) {
    const p = pos.get(site)
    const offsets = ringOffsets(list.length)
    list.forEach((v, i) => {
      const d = v.data as Data
      const state = stateOf(v.id)
      const trips = tripsOf.get(v.id) ?? []
      const type = str(d, 'type').toLowerCase()
      entities.push({
        id: v.id,
        kind: 'vehicle',
        title: `Truck ${v.id}`,
        subtitle: `${type || 'vehicle'} · home site ${name(site)}`,
        state,
        facts: [
          ['Status', VEHICLE_STATE[state].label],
          ['Planned trips', trips.length ? trips.map((t) => `${t.id} ${str(t.data as Data, 'origin')}→${str(t.data as Data, 'destination')}`).join(', ') : 'none'],
          ['Drawn at', 'home site (planned base, not GPS)'],
        ],
        located: Boolean(p),
      })
      if (p)
        markers.push({
          id: v.id,
          label: v.id,
          position: p,
          shape: 'unit',
          tone: VEHICLE_STATE[state].tone,
          icon: state === 'incident' ? 'alert' : 'truck',
          offset: offsets[i],
          group: state,
          description: `Truck ${v.id}, ${VEHICLE_STATE[state].label.toLowerCase()}, home site ${name(site)} (planned base, not a live position)`,
        })
    })
  }

  const lines: MapLineSpec[] = []
  const seen = new Set<string>()
  for (const l of lanes) {
    const d = l.data as Data
    const [a, b] = [str(d, 'origin'), str(d, 'destination')]
    const key = [a, b].sort().join('|')
    const pa = pos.get(a)
    const pb = pos.get(b)
    if (!pa || !pb || seen.has(key)) continue
    seen.add(key)
    lines.push({ id: `lane:${key}`, from: pa, to: pb, tone: 'neutral', dashed: true })
  }
  if (selectedVehicle) {
    for (const t of tripsOf.get(selectedVehicle) ?? []) {
      const d = t.data as Data
      const pa = pos.get(str(d, 'origin'))
      const pb = pos.get(str(d, 'destination'))
      if (pa && pb) lines.push({ id: `trip:${t.id}`, from: pa, to: pb, tone: stateOf(selectedVehicle) === 'incident' ? 'danger' : 'primary', dashed: true, emphasis: true })
    }
  }

  const count = (s: VehicleState) => vehicles.filter((v) => stateOf(v.id) === s).length
  const legend: MapLegendItem[] = [
    { group: 'planned', label: VEHICLE_STATE.planned.label, tone: 'primary', count: count('planned') },
    { group: 'idle', label: VEHICLE_STATE.idle.label, tone: 'neutral', count: count('idle') },
    { group: 'incident', label: VEHICLE_STATE.incident.label, tone: 'danger', count: count('incident') },
    { group: 'sites', label: 'Sites', tone: 'graphite', count: pos.size },
  ]
  return { markers, lines, legend, entities, locatedSites: pos.size, totalSites: sites.length }
}

/** travel_min of a lane between two sites, either direction (for popups). */
export function laneMinutes(lanes: RecordLike[], a: string, b: string): number | null {
  for (const l of lanes) {
    const d = l.data as Data
    if ([str(d, 'origin'), str(d, 'destination')].sort().join('|') === [a, b].sort().join('|')) return num(d, 'travel_min')
  }
  return null
}
