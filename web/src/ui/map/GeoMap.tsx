import { AttributionControl, LngLatBounds, Map as MapLibre, Marker, setWorkerUrl } from 'maplibre-gl'
import type { GeoJSONSource, LineLayerSpecification } from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import { useEffect, useEffectEvent, useImperativeHandle, useMemo, useRef, useState, type Ref } from 'react'
import { createPortal } from 'react-dom'
import { useReducedMotion } from '@/ui/useReducedMotion'
import { paintOverrides, readPalette, styleUrl } from './basemap'
import { MarkerChip } from './MarkerChip'
import type { LngLat, MapLineSpec, MapMarkerSpec, MapTone } from './types'

setWorkerUrl(workerUrl)

/**
 * The MapLibre renderer (the only file that imports maplibre-gl; loaded lazily, see LazyGeoMap).
 * Draws a recoloured light basemap, straight connection lines and DOM markers rendered by React
 * (MarkerChip), so chips use the design system. Selection, filters and lists are the caller's.
 */
export interface GeoMapHandle {
  fit: () => void
  zoomIn: () => void
  zoomOut: () => void
}

export interface GeoMapProps {
  markers: MapMarkerSpec[]
  lines: MapLineSpec[]
  selectedId?: string | null
  onSelect?: (id: string | null) => void
  /** Accessible name of the map region. */
  label: string
  ref?: Ref<GeoMapHandle>
  /** Called once if the basemap style cannot be loaded (offline, provider down). */
  onBasemapError?: () => void
}

const TONE_VAR: Record<MapTone, string> = {
  primary: '--trace-primary',
  teal: '--trace-teal',
  warning: '--trace-amber',
  danger: '--trace-danger-fill',
  neutral: '--trace-chart-neutral',
  graphite: '--trace-graphite',
}

function toneColor(tone: MapTone): string {
  return getComputedStyle(document.documentElement).getPropertyValue(TONE_VAR[tone]).trim() || '#0b7d3b'
}

function linesGeoJSON(lines: MapLineSpec[]) {
  return {
    type: 'FeatureCollection' as const,
    features: lines.map((l) => ({
      type: 'Feature' as const,
      properties: { id: l.id, color: toneColor(l.tone), dashed: Boolean(l.dashed), width: l.emphasis ? 3.5 : 2 },
      geometry: { type: 'LineString' as const, coordinates: [l.from, l.to] },
    })),
  }
}

/** Room for the truck chips drawn above a site (ring offsets) and the overlays at the edges. */
const FIT_PADDING = { top: 120, bottom: 64, left: 80, right: 80 }

function boundsOf(points: LngLat[]): LngLatBounds | null {
  if (!points.length) return null
  const b = new LngLatBounds(points[0], points[0])
  for (const p of points) b.extend(p)
  return b
}

export function GeoMap({ markers, lines, selectedId, onSelect, label, ref, onBasemapError }: GeoMapProps) {
  const container = useRef<HTMLDivElement>(null)
  const map = useRef<MapLibre | null>(null)
  const [ready, setReady] = useState(false)
  const reduced = useReducedMotion()
  const placed = useRef(new Map<string, Marker>())
  // one host element per marker id; React renders the chip into it through a portal
  const idKey = markers.map((m) => m.id).join('|')
  const hosts = useMemo(() => {
    const h = new Map<string, HTMLDivElement>()
    for (const id of idKey.split('|').filter(Boolean)) {
      const el = document.createElement('div')
      el.className = 'trace-marker'
      h.set(id, el)
    }
    return h
  }, [idKey])

  const points = useMemo(() => markers.map((m) => m.position), [markers])

  const fit = (animate: boolean) => {
    const m = map.current
    const b = boundsOf(points)
    if (!m || !b) return
    if (b.getNorthEast().distanceTo(b.getSouthWest()) < 50) {
      m.jumpTo({ center: b.getCenter(), zoom: 11 })
      return
    }
    m.fitBounds(b, { padding: FIT_PADDING, maxZoom: 12, duration: animate && !reduced ? 500 : 0 })
  }

  useImperativeHandle(ref, () => ({
    fit: () => fit(true),
    zoomIn: () => map.current?.zoomIn({ duration: reduced ? 0 : 250 }),
    zoomOut: () => map.current?.zoomOut({ duration: reduced ? 0 : 250 }),
  }))

  const initialBounds = useEffectEvent(() => boundsOf(points))
  const basemapFailed = useEffectEvent(() => onBasemapError?.())

  // create the map once
  useEffect(() => {
    if (!container.current) return
    const b = initialBounds()
    const m = new MapLibre({
      container: container.current,
      style: styleUrl(),
      attributionControl: false,
      cooperativeGestures: true,
      dragRotate: false,
      pitchWithRotate: false,
      ...(b ? { bounds: b, fitBoundsOptions: { padding: FIT_PADDING, maxZoom: 12 } } : { center: [2.35, 46.6], zoom: 5 }),
    })
    m.touchZoomRotate.disableRotation()
    // the style credits OpenFreeMap, OpenMapTiles and OpenStreetMap itself (mandatory; kept visible)
    m.addControl(new AttributionControl({ compact: true }), 'bottom-right')
    let failed = false
    m.on('error', (e) => {
      // a failing style or source: tell the caller once; markers still draw on the canvas
      if (!failed && /style|source|tile|fetch/i.test(String(e.error?.message ?? ''))) {
        failed = true
        basemapFailed()
      }
    })
    m.on('load', () => {
      const palette = readPalette()
      for (const o of paintOverrides(m.getStyle().layers ?? [], palette)) {
        try {
          m.setPaintProperty(o.layer, o.property as Parameters<MapLibre['setPaintProperty']>[1], o.value)
        } catch {
          /* a layer without that property in another provider's style: keep its own */
        }
      }
      m.addSource('trace-lines', { type: 'geojson', data: linesGeoJSON([]) })
      const paint: LineLayerSpecification['paint'] = { 'line-color': ['get', 'color'], 'line-width': ['get', 'width'], 'line-opacity': 0.85 }
      m.addLayer({ id: 'trace-lines-solid', type: 'line', source: 'trace-lines', filter: ['!', ['get', 'dashed']], layout: { 'line-cap': 'round' }, paint })
      m.addLayer({ id: 'trace-lines-dashed', type: 'line', source: 'trace-lines', filter: ['get', 'dashed'], paint: { ...paint, 'line-dasharray': [2, 2] } })
      setReady(true)
    })
    map.current = m
    const registry = placed.current
    return () => {
      for (const marker of registry.values()) marker.remove()
      registry.clear()
      m.remove()
      map.current = null
    }
  }, [])

  // lines
  useEffect(() => {
    if (!ready) return
    ;(map.current?.getSource('trace-lines') as GeoJSONSource | undefined)?.setData(linesGeoJSON(lines))
  }, [lines, ready])

  // place the host elements on the map; positions and offsets follow the specs
  useEffect(() => {
    const m = map.current
    if (!m) return
    const registry = placed.current
    for (const [id, marker] of registry) {
      if (marker.getElement() !== hosts.get(id)) {
        marker.remove()
        registry.delete(id)
      }
    }
    for (const spec of markers) {
      const el = hosts.get(spec.id)
      if (!el) continue
      const existing = registry.get(spec.id)
      if (existing) existing.setLngLat(spec.position).setOffset(spec.offset ?? [0, 0])
      else registry.set(spec.id, new Marker({ element: el, anchor: 'bottom', offset: spec.offset ?? [0, 0] }).setLngLat(spec.position).addTo(m))
    }
  }, [markers, hosts])

  // fit when the set of positions changes (not on every render)
  const fitKey = points.map((p) => p.join(',')).join(';')
  const refit = useEffectEvent(() => fit(false))
  useEffect(() => {
    if (ready) refit()
  }, [fitKey, ready])

  return (
    <div className="relative size-full">
      <div ref={container} role="region" aria-label={label} className="trace-map size-full" />
      {markers.map((spec) => {
        const host = hosts.get(spec.id)
        if (!host) return null
        return createPortal(
          <MarkerChip spec={spec} selected={spec.id === selectedId} onSelect={() => onSelect?.(spec.id === selectedId ? null : spec.id)} />,
          host,
          spec.id,
        )
      })}
    </div>
  )
}

export default GeoMap
