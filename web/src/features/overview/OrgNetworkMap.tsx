import { Building2, Truck, Warehouse } from 'lucide-react'
import { useState } from 'react'
import type { NetworkRecord } from '@/api/types'
import { cn } from '@/ui/utils'
import { fitView, layout } from './mapLayout'

type Data = Record<string, unknown>
const str = (d: Data, k: string) => (typeof d[k] === 'string' ? (d[k] as string) : '')

/**
 * Schematic map of an organization's own network (sites, roads, trucks at their home site).
 * Not to scale: the network has no coordinates, so hubs sit on an inner ring and other sites
 * on an outer ring, in id order (the same drawing every time). Every figure is a count of the
 * organization's records; nothing is invented. A list under the drawing says the same in text.
 */

export function OrgNetworkMap({
  sites,
  lanes,
  vehicles,
}: {
  sites: NetworkRecord[]
  lanes: NetworkRecord[]
  vehicles: NetworkRecord[]
}) {
  const [selected, setSelected] = useState<string | null>(null)
  if (sites.length === 0) return <p className="text-muted-foreground">No depots or customers in the network yet.</p>

  const hubs = new Set(sites.filter((s) => str(s.data as Data, 'kind') === 'HUB').map((s) => s.id))
  const pos = layout(
    sites.map((s) => s.id),
    hubs,
  )
  const name = (id: string) => str((sites.find((s) => s.id === id)?.data ?? {}) as Data, 'name') || id
  const trucksAt = (id: string) => vehicles.filter((v) => str(v.data as Data, 'site_id') === id)
  // one line per pair of places, whichever direction the road is recorded in
  const seen = new Set<string>()
  const roads = lanes.flatMap((l) => {
    const d = l.data as Data
    const a = str(d, 'origin')
    const b = str(d, 'destination')
    const key = [a, b].sort().join('|')
    if (!pos.has(a) || !pos.has(b) || seen.has(key)) return []
    seen.add(key)
    return [{ a, b, key, minutes: typeof d.travel_min === 'number' ? d.travel_min : null }]
  })
  const chosen = selected ? sites.find((s) => s.id === selected) : undefined

  return (
    <div className="space-y-3">
      <svg
        viewBox={fitView(pos.values())}
        role="img"
        aria-label={`Schematic map: ${sites.length} places, ${roads.length} roads, ${vehicles.length} trucks`}
        className="mx-auto h-72 w-full max-w-3xl"
        preserveAspectRatio="xMidYMid meet"
      >
        {roads.map((r) => {
          const [x1, y1] = pos.get(r.a)!
          const [x2, y2] = pos.get(r.b)!
          const on = selected === r.a || selected === r.b
          return (
            <line
              key={r.key}
              x1={x1}
              y1={y1}
              x2={x2}
              y2={y2}
              className={cn(on ? 'stroke-primary' : 'stroke-border-strong')}
              strokeWidth={on ? 0.8 : 0.4}
            />
          )
        })}
        {sites.map((s) => {
          const [x, y] = pos.get(s.id)!
          const hub = hubs.has(s.id)
          const n = trucksAt(s.id).length
          return (
            <g key={s.id}>
              <circle
                cx={x}
                cy={y}
                r={hub ? 3.4 : 2.4}
                className={cn(
                  hub ? 'fill-primary' : 'fill-card stroke-primary',
                  selected === s.id && 'stroke-foreground',
                )}
                strokeWidth={0.6}
              />
              <text x={x} y={y + (hub ? 6.6 : 5.4)} textAnchor="middle" className="fill-foreground" fontSize={2.6}>
                {s.id}
              </text>
              {n > 0 && (
                <text x={x + 4.2} y={y + 0.8} className="fill-muted-foreground" fontSize={2.3}>
                  {n} {n === 1 ? 'truck' : 'trucks'}
                </text>
              )}
            </g>
          )
        })}
      </svg>
      <ul aria-label="Places" className="flex flex-wrap gap-2 text-xs">
        {sites.map((s) => (
          <li key={s.id}>
            <button
              type="button"
              aria-pressed={selected === s.id}
              onClick={() => setSelected(selected === s.id ? null : s.id)}
              className={cn(
                'flex items-center gap-1 rounded border border-border px-2 py-1 hover:bg-muted',
                selected === s.id && 'border-primary bg-primary/10',
              )}
            >
              {hubs.has(s.id) ? <Warehouse aria-hidden className="size-3.5" /> : <Building2 aria-hidden className="size-3.5" />}
              {s.id}
            </button>
          </li>
        ))}
      </ul>
      {chosen && (
        <p role="status" className="text-sm">
          <span className="font-medium">{name(chosen.id)}</span> ({hubs.has(chosen.id) ? 'hub' : 'customer or site'}) ·{' '}
          <Truck aria-hidden className="inline size-3.5" /> {trucksAt(chosen.id).map((v) => v.id).join(', ') || 'no trucks based here'} ·{' '}
          {roads.filter((r) => r.a === chosen.id || r.b === chosen.id).length} roads
        </p>
      )}
    </div>
  )
}
