import { CircleHelp, MoveRight } from 'lucide-react'
import { KIND_ICON } from './kinds'

/**
 * "How to read this map": what each box and arrow means, for someone seeing TRACE for the
 * first time (a new dispatcher, a jury member). Example ids are the ones on the demo map.
 */
const ITEMS = [
  { kind: 'VEHICLE', name: 'Truck', id: 'T-07', meaning: null },
  { kind: 'LEG', name: 'Route', id: 'L-12', meaning: 'a planned drive between two sites' },
  { kind: 'SHIPMENT', name: 'Shipment', id: 'SH-21', meaning: 'goods due at a customer by a set time' },
] as const

export function MapKey() {
  return (
    <div
      role="note"
      aria-label="How to read this map"
      className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground"
      data-testid="map-key"
    >
      <span className="flex items-center gap-1 font-semibold text-foreground">
        <CircleHelp className="size-3.5" aria-hidden />
        How to read
      </span>
      {ITEMS.map(({ kind, name, id, meaning }) => {
        const Icon = KIND_ICON[kind]
        return (
          <span key={kind} className="flex items-center gap-1">
            <Icon className="size-3.5 shrink-0" aria-hidden />
            <span>
              <span className="font-medium text-foreground">{name}</span> <span className="font-mono">{id}</span>
              {meaning && <>: {meaning}</>}
            </span>
          </span>
        )
      })}
      <span className="flex items-center gap-1">
        <MoveRight className="size-3.5 shrink-0" aria-hidden />
        <span>
          <span className="font-medium text-foreground">Arrow</span>: the right box needs the left one (late left, late
          right)
        </span>
      </span>
    </div>
  )
}
