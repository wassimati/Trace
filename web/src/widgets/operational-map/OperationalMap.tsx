import { Info, List, Map as MapIcon } from 'lucide-react'
import { useMemo, useRef, useState } from 'react'
import { canDrawMap, LazyGeoMap, MapControls, MapLegend, TONE_FILL, type GeoMapHandle } from '@/ui/map'
import { cn } from '@/ui/utils'
import { buildOperationalMap, VEHICLE_STATE, type MapInput } from './model'
import { SchematicMap } from './SchematicMap'

type View = 'map' | 'list'

/**
 * TRACE's operational map: the organization's sites (positions from D-95 `location`) and its
 * trucks at their home sites, on a light basemap. Falls back to the labelled schematic drawing
 * when no site has a position or WebGL is unavailable. A list view says the same in text.
 */
export function OperationalMap({
  input,
  title = 'Network map',
  height = 'h-[440px]',
  origin,
}: {
  input: Omit<MapInput, 'selectedVehicle'>
  title?: string
  height?: string
  /** Data origin shown on the map, e.g. "Demo data (synthetic)" or "Your network". */
  origin?: string
}) {
  const [selected, setSelected] = useState<string | null>(null)
  const [hidden, setHidden] = useState<Set<string>>(new Set())
  const [view, setView] = useState<View>('map')
  const [expanded, setExpanded] = useState(false)
  const [basemapDown, setBasemapDown] = useState(false)
  const handle = useRef<GeoMapHandle>(null)
  const webgl = useMemo(() => canDrawMap(), [])

  const model = useMemo(() => buildOperationalMap({ ...input, selectedVehicle: selected }), [input, selected])
  const markers = useMemo(() => model.markers.filter((m) => !m.group || !hidden.has(m.group)), [model.markers, hidden])
  const chosen = model.entities.find((e) => e.id === selected)
  const geographic = model.locatedSites > 0 && webgl

  const toggle = (g: string) =>
    setHidden((h) => {
      const n = new Set(h)
      if (n.has(g)) n.delete(g)
      else n.add(g)
      return n
    })

  const positionNote =
    model.locatedSites === 0
      ? 'Schematic: no site has a recorded position, so places are drawn on rings, not to scale.'
      : model.locatedSites < model.totalSites
        ? `${model.locatedSites} of ${model.totalSites} sites have a position; the others are in the list only.`
        : 'Sites at their recorded positions.'

  return (
    <section
      aria-label={title}
      className={cn(
        'flex min-w-0 flex-col overflow-hidden rounded-card border border-border bg-card shadow-card',
        expanded && 'fixed inset-3 z-50 sm:inset-6',
      )}
    >
      <header className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-3">
        <h2 className="text-[15px] font-semibold">{title}</h2>
        {origin && <span className="rounded-full bg-surface-2 px-2 py-0.5 text-[11px] font-medium text-muted-foreground">{origin}</span>}
        <div role="group" aria-label="View" className="ml-auto flex rounded-lg border border-border bg-surface-2 p-0.5">
          {(['map', 'list'] as const).map((v) => (
            <button
              key={v}
              type="button"
              aria-pressed={view === v}
              onClick={() => setView(v)}
              className={cn(
                'flex items-center gap-1 rounded-md px-2.5 py-1 text-[12px] font-medium text-muted-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none',
                view === v && 'bg-card text-foreground shadow-card',
              )}
            >
              {v === 'map' ? <MapIcon aria-hidden className="size-3.5" /> : <List aria-hidden className="size-3.5" />}
              {v === 'map' ? 'Map' : 'List'}
            </button>
          ))}
        </div>
      </header>

      {view === 'map' ? (
        <div className={cn('relative min-h-0', expanded ? 'flex-1' : height)}>
          {geographic ? (
            <>
              <LazyGeoMap
                ref={handle}
                label={`${title}: ${model.locatedSites} sites and ${markers.filter((m) => m.shape === 'unit').length} trucks at their home sites`}
                markers={markers}
                lines={model.lines}
                selectedId={selected}
                onSelect={setSelected}
                onBasemapError={() => setBasemapDown(true)}
              />
              <MapControls
                className="absolute top-3 right-3"
                onZoomIn={() => handle.current?.zoomIn()}
                onZoomOut={() => handle.current?.zoomOut()}
                onFit={() => handle.current?.fit()}
                expanded={expanded}
                onToggleExpanded={() => setExpanded((e) => !e)}
              />
            </>
          ) : (
            <div className="flex size-full items-center justify-center overflow-auto bg-surface-2 p-4">
              <SchematicMap sites={input.sites} lanes={input.lanes} vehicles={input.vehicles} />
            </div>
          )}
          <div className="pointer-events-none absolute inset-x-3 bottom-3 flex flex-col gap-2 pr-28">
            {chosen && (
              <div role="status" className="pointer-events-auto max-w-sm self-start rounded-lg border border-border bg-card p-3 text-[13px] shadow-overlay">
                <p className="font-semibold">{chosen.title}</p>
                <p className="text-muted-foreground">{chosen.subtitle}</p>
                <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5">
                  {chosen.facts.map(([k, v]) => (
                    <div key={k} className="contents">
                      <dt className="text-muted-foreground">{k}</dt>
                      <dd>{v}</dd>
                    </div>
                  ))}
                </dl>
              </div>
            )}
          </div>
        </div>
      ) : (
        <EntityList model={model} selected={selected} onSelect={setSelected} height={expanded ? 'flex-1' : height} />
      )}

      {view === 'map' && geographic && (
        <MapLegend items={model.legend} hidden={hidden} onToggle={toggle} className="border-t border-border px-3 py-1.5" />
      )}
      <p className="flex items-start gap-1.5 border-t border-border px-4 py-2 text-[12px] text-muted-foreground">
        <Info aria-hidden className="mt-0.5 size-3.5 shrink-0" />
        <span>
          {positionNote} Trucks are shown at their home site (planned base), not a live GPS position. Lines are straight connections, not
          roads.
          {basemapDown && ' The background map could not be loaded; the network is still drawn.'}
        </span>
      </p>
    </section>
  )
}

function EntityList({
  model,
  selected,
  onSelect,
  height,
}: {
  model: ReturnType<typeof buildOperationalMap>
  selected: string | null
  onSelect: (id: string | null) => void
  height: string
}) {
  return (
    <ul aria-label="Sites and trucks" className={cn('divide-y divide-border overflow-auto', height)}>
      {model.entities.map((e) => (
        <li key={e.id}>
          <button
            type="button"
            aria-pressed={selected === e.id}
            onClick={() => onSelect(selected === e.id ? null : e.id)}
            className={cn('flex w-full items-center gap-3 px-4 py-2.5 text-left text-[13px] hover:bg-surface-2', selected === e.id && 'bg-primary-soft')}
          >
            <span
              aria-hidden
              className={cn('size-2.5 shrink-0 rounded-full', e.kind === 'site' ? 'bg-graphite' : TONE_FILL[VEHICLE_STATE[e.state ?? 'idle'].tone])}
            />
            <span className="min-w-0 flex-1">
              <span className="font-medium">{e.title}</span>
              <span className="block truncate text-muted-foreground">{e.subtitle}</span>
            </span>
            <span className="text-[12px] text-muted-foreground">{e.kind === 'vehicle' ? VEHICLE_STATE[e.state ?? 'idle'].label : e.located ? 'Located' : 'No position'}</span>
          </button>
        </li>
      ))}
    </ul>
  )
}
