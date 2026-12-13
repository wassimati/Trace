/**
 * Map primitives (shared design system: no TRACE business logic, no API calls).
 * Positions are [longitude, latitude] (WGS 84). Domain adapters live in src/widgets/operational-map.
 */
export type LngLat = [number, number]

/** Visual tone of a marker or line; the meaning is always repeated in text (label, legend). */
export type MapTone = 'primary' | 'teal' | 'warning' | 'danger' | 'neutral' | 'graphite'

export interface MapMarkerSpec {
  id: string
  /** Text of the white chip above the marker (or inside a dark site pill). */
  label: string
  position: LngLat
  /** `site`: dark/white pill with a building icon. `unit`: small coloured disc (a vehicle). */
  shape: 'site' | 'unit'
  tone: MapTone
  /** Icon name from the small set the map knows (kept here so markers stay library-agnostic). */
  icon?: 'truck' | 'hub' | 'pin' | 'alert'
  /** Units drawn around the same site get a pixel offset so they do not overlap. */
  offset?: [number, number]
  /** Used by the legend/filter: markers whose group is hidden are not drawn. */
  group?: string
  /** Shown to screen readers and in the list view, e.g. "Truck T-07, home site North Hub". */
  description: string
}

export interface MapLineSpec {
  id: string
  from: LngLat
  to: LngLat
  tone: MapTone
  /** Dashed = a connection drawn as a straight line, not a road geometry. */
  dashed?: boolean
  emphasis?: boolean
}

export interface MapLegendItem {
  group: string
  label: string
  tone: MapTone
  count?: number
}
