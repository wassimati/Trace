/**
 * Basemap configuration: which tile style is used and how it is recoloured to the TRACE palette.
 * Provider: OpenFreeMap (https://openfreemap.org) — free, no key, no registration, OpenMapTiles
 * schema on OpenStreetMap data. Attribution is mandatory and is shown by the map.
 * Swap the provider with VITE_TRACE_MAP_STYLE_URL (any MapLibre style using the OpenMapTiles
 * layer names recolours the same way; others are shown with their own colours).
 * Details, limits and deployment notes: docs/design/map-architecture.md.
 */
export const DEFAULT_STYLE_URL = 'https://tiles.openfreemap.org/styles/positron'

export function styleUrl(): string {
  const configured = import.meta.env.VITE_TRACE_MAP_STYLE_URL as string | undefined
  return configured?.trim() || DEFAULT_STYLE_URL
}

/** Basemap colours, read from the design tokens (src/styles/tokens.css, --trace-map-*). */
export interface BasemapPalette {
  land: string
  park: string
  water: string
  road: string
  roadMajor: string
  label: string
}

export function readPalette(el: Element = document.documentElement): BasemapPalette {
  const css = getComputedStyle(el)
  const v = (name: string, fallback: string) => css.getPropertyValue(`--trace-map-${name}`).trim() || fallback
  return {
    land: v('land', '#f3f4f2'),
    park: v('park', '#c9ecd2'),
    water: v('water', '#9fd8ee'),
    road: v('road', '#ffffff'),
    roadMajor: v('road-major', '#e3e7e3'),
    label: v('label', '#6f7771'),
  }
}

type Layer = { id: string; type: string }
type Override = { layer: string; property: string; value: string | number }

/**
 * Paint overrides that give the light basemap TRACE's look (mint parks, cyan water, white roads,
 * subdued labels). Pure: tested without a map. Unknown layers are left as they are.
 */
export function paintOverrides(layers: readonly Layer[], p: BasemapPalette): Override[] {
  const out: Override[] = []
  for (const { id, type } of layers) {
    const set = (property: string, value: string | number) => out.push({ layer: id, property, value })
    if (type === 'background') set('background-color', p.land)
    else if (type === 'fill' && /park|wood|grass|forest|landcover_(wood|grass)|national/.test(id)) {
      set('fill-color', p.park)
      set('fill-opacity', 0.9)
    } else if (type === 'fill' && /^water|ocean|lake/.test(id)) set('fill-color', p.water)
    else if (type === 'line' && /waterway|river/.test(id)) set('line-color', p.water)
    else if (type === 'fill' && /residential|landuse/.test(id)) set('fill-color', p.land)
    else if (type === 'line' && /(motorway|major|trunk|primary).*(inner|subtle)?$/.test(id) && !/casing/.test(id)) set('line-color', p.roadMajor)
    else if (type === 'line' && /highway_minor|minor|path|street|secondary|tertiary/.test(id) && !/casing/.test(id)) set('line-color', p.road)
    else if (type === 'symbol' && /label|name/.test(id)) set('text-color', p.label)
  }
  return out
}
