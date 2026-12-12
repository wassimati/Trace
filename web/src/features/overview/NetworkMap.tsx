import { CircleAlert, Truck, Warehouse, Building2, X } from 'lucide-react'
import { useState } from 'react'
import type { World } from '@/api/types'
import { truckType, type WorldIndex } from '@/features/guided/labels'
import { Card } from '@/ui/card'
import { cn } from '@/ui/utils'
import { formatSimTime } from './demo'

type Location = World['locations'][number]
type Vehicle = World['vehicles'][number]

/**
 * Schematic network map (not to scale: the API has no coordinates). Places sit at fixed
 * positions for the demo world's ids and on a circle for any other world; roads come from the
 * world's travel table. Trucks are drawn at their start location at the decision time. Hubs
 * and trucks are buttons: choosing one shows its details under the map.
 */
const KNOWN: Record<string, [number, number]> = {
  'HUB-N': [25, 28],
  'HUB-S': [50, 74],
  'CLINIC-E': [80, 32],
}

function positions(locations: Location[]): Map<string, [number, number]> {
  const out = new Map<string, [number, number]>()
  const unknown = locations.filter((l) => !KNOWN[l.id])
  locations.forEach((l) => {
    const known = KNOWN[l.id]
    if (known) return void out.set(l.id, known)
    const i = unknown.indexOf(l)
    const angle = (2 * Math.PI * i) / Math.max(unknown.length, 1)
    out.set(l.id, [50 + 34 * Math.cos(angle), 50 + 30 * Math.sin(angle)])
  })
  return out
}

type Selected = { kind: 'place'; id: string } | { kind: 'truck'; id: string } | null

export function NetworkMap({ index, incidentTruck, decisionTime }: { index: WorldIndex; incidentTruck: string; decisionTime: number }) {
  const { world } = index
  const pos = positions(world.locations)
  const [selected, setSelected] = useState<Selected>(null)
  const roads = world.travel.filter((t) => t.origin < t.destination || !world.travel.some((u) => u.origin === t.destination && u.destination === t.origin))
  const trucksAt = (placeId: string) => world.vehicles.filter((v) => v.location === placeId)

  return (
    <Card
      className="h-full"
      title="Network"
      subtitle={`Places, roads and trucks at ${formatSimTime(decisionTime)}. Schematic, not to scale.`}
      actions={
        <ul aria-label="Map key" className="hidden flex-wrap gap-3 text-xs text-muted-foreground sm:flex">
          <li className="flex items-center gap-1">
            <Warehouse aria-hidden className="size-3.5" /> Hub
          </li>
          <li className="flex items-center gap-1">
            <Building2 aria-hidden className="size-3.5" /> Customer
          </li>
          <li className="flex items-center gap-1">
            <Truck aria-hidden className="size-3.5" /> Truck
          </li>
          <li className="flex items-center gap-1 text-incident">
            <CircleAlert aria-hidden className="size-3.5" /> Broken down
          </li>
        </ul>
      }
    >
      <div className="relative h-80 overflow-hidden rounded-lg border border-border bg-surface-2 bg-[radial-gradient(var(--trace-border-strong)_1px,transparent_1px)] xl:h-[22rem] [background-size:16px_16px]">
        {/* the drawing area is inset so labels near the edges stay inside on phones */}
        <div className="absolute inset-y-0 right-12 left-14 sm:inset-x-6">
          <svg aria-hidden className="absolute inset-0 size-full" viewBox="0 0 100 100" preserveAspectRatio="none">
            {roads.map((r) => {
              const a = pos.get(r.origin)
              const b = pos.get(r.destination)
              if (!a || !b) return null
              return (
                <line
                  key={`${r.origin}-${r.destination}`}
                  x1={a[0]}
                  y1={a[1]}
                  x2={b[0]}
                  y2={b[1]}
                  stroke="var(--trace-chart-neutral)"
                  strokeWidth={2}
                  strokeDasharray="6 5"
                  vectorEffect="non-scaling-stroke"
                  strokeLinecap="round"
                />
              )
            })}
          </svg>
          {world.locations.map((l) => {
            const [x, y] = pos.get(l.id)!
            const Icon = l.kind === 'HUB' ? Warehouse : Building2
            const trucks = trucksAt(l.id)
            return (
              <div key={l.id} className="absolute -translate-x-1/2 -translate-y-1/2" style={{ left: `${x}%`, top: `${y}%` }}>
                <button
                  type="button"
                  aria-pressed={selected?.kind === 'place' && selected.id === l.id}
                  onClick={() => setSelected({ kind: 'place', id: l.id })}
                  className="flex items-center gap-1.5 rounded-full bg-graphite px-3 py-1.5 text-xs font-medium whitespace-nowrap text-on-graphite shadow-card focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:outline-none aria-pressed:ring-2 aria-pressed:ring-primary"
                >
                  <Icon aria-hidden className="size-3.5" />
                  {l.name}
                </button>
                {trucks.length > 0 && (
                  <ul aria-label={`Trucks at ${l.name}`} className="mx-auto mt-1.5 flex max-w-[9.5rem] flex-wrap justify-center gap-1 sm:max-w-none sm:flex-nowrap">
                    {trucks.map((v) => (
                      <li key={v.id}>
                        <TruckMarker
                          vehicle={v}
                          broken={v.id === incidentTruck}
                          pressed={selected?.kind === 'truck' && selected.id === v.id}
                          onSelect={() => setSelected({ kind: 'truck', id: v.id })}
                        />
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )
          })}
        </div>
      </div>
      <Details selected={selected} index={index} incidentTruck={incidentTruck} onClose={() => setSelected(null)} />
    </Card>
  )
}

function TruckMarker({ vehicle, broken, pressed, onSelect }: { vehicle: Vehicle; broken: boolean; pressed: boolean; onSelect: () => void }) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      aria-label={`Truck ${vehicle.id}${broken ? ', broken down' : ''}`}
      onClick={onSelect}
      className={cn(
        'relative flex items-center gap-1 rounded-full border px-1.5 py-0.5 text-[11px] font-medium shadow-card focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none',
        broken ? 'border-incident bg-incident text-white' : 'border-border-strong bg-card text-foreground',
        pressed && 'ring-2 ring-primary',
      )}
    >
      {broken && <span aria-hidden className="absolute inset-0 animate-ping rounded-full bg-incident opacity-40" />}
      {broken ? <CircleAlert aria-hidden className="relative size-3" /> : <Truck aria-hidden className="size-3" />}
      <span className="relative font-mono">{vehicle.id}</span>
    </button>
  )
}

function Details({ selected, index, incidentTruck, onClose }: { selected: Selected; index: WorldIndex; incidentTruck: string; onClose: () => void }) {
  if (!selected) {
    return <p className="mt-3 text-sm text-muted-foreground">Choose a place or a truck on the map to see its details.</p>
  }
  const { world } = index
  let title: string
  let lines: string[]
  if (selected.kind === 'truck') {
    const v = index.truck(selected.id)!
    const trips = world.legs.filter((l) => l.vehicle_id === v.id)
    title = `Truck ${v.id}, ${truckType(v)}, ${v.capacity_pallets} pallets`
    lines = [
      v.id === incidentTruck ? 'Broken down: waiting for the repair.' : `Starts the day at ${index.placeName(v.location)}.`,
      ...(trips.length
        ? trips.map(
            (l) => `Trip ${l.id}: ${index.placeName(l.origin)} → ${index.placeName(l.destination)}, leaves ${formatSimTime(l.planned_dep)}`,
          )
        : ['No trips planned today (spare truck).']),
    ]
  } else {
    const place = world.locations.find((l) => l.id === selected.id)!
    const leaving = world.legs.filter((l) => l.origin === place.id)
    const arriving = world.legs.filter((l) => l.destination === place.id)
    title = `${place.name} (${place.kind === 'HUB' ? 'hub' : 'customer'})`
    lines = [
      `${world.vehicles.filter((v) => v.location === place.id).length} trucks start here.`,
      `${leaving.length} trips leave, ${arriving.length} arrive today.`,
    ]
  }
  return (
    <div role="region" aria-label="Selected on the map" className="mt-3 flex items-start justify-between gap-3 rounded-xl bg-muted p-3 text-sm">
      <div>
        <p className="font-medium">{title}</p>
        <ul className="mt-1 space-y-0.5 text-muted-foreground">
          {lines.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      </div>
      <button
        type="button"
        aria-label="Close details"
        onClick={onClose}
        className="rounded-md p-1 text-muted-foreground hover:bg-card hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
      >
        <X aria-hidden className="size-4" />
      </button>
    </div>
  )
}
