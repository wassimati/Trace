import { CircleAlert, Clock, Truck } from 'lucide-react'
import { truckType, type WorldIndex } from '@/features/guided/labels'
import { Card } from '@/ui/card'
import { cn } from '@/ui/utils'
import { formatSimTime } from './demo'

/**
 * Active fleet: every truck with its trips today, as planned in the world data. The broken
 * truck says so (icon + words). Times are the plan's (departure + load + travel + unload).
 */
export function FleetList({ index, incidentTruck }: { index: WorldIndex; incidentTruck: string }) {
  const { world } = index
  const rows = world.vehicles
    .map((v) => ({ v, trips: world.legs.filter((l) => l.vehicle_id === v.id).sort((a, b) => a.planned_dep - b.planned_dep) }))
    .sort((a, b) => Number(b.v.id === incidentTruck) - Number(a.v.id === incidentTruck) || (a.trips[0]?.planned_dep ?? 1e9) - (b.trips[0]?.planned_dep ?? 1e9))

  return (
    <Card title="Active fleet" subtitle={`${world.vehicles.length} trucks and their trips today.`} padding="none">
      <ul className="divide-y divide-border">
        {rows.map(({ v, trips }) => {
          const broken = v.id === incidentTruck
          const trip = trips[0]
          return (
            <li key={v.id} className="px-5 py-3">
              <div className="flex items-center justify-between gap-3">
                <p className="flex items-center gap-2 text-sm font-medium">
                  <Truck aria-hidden className="size-4 text-muted-foreground" />
                  <span className="font-mono">{v.id}</span>
                  <span className="font-normal text-muted-foreground">{truckType(v)}</span>
                </p>
                <Status broken={broken} hasTrip={Boolean(trip)} />
              </div>
              {trip ? (
                <div className="mt-2 grid grid-cols-[1fr_auto_1fr] items-center gap-3 text-sm">
                  <div className="min-w-0">
                    <p className="truncate font-medium">{index.placeName(trip.origin)}</p>
                    <p className="text-xs text-muted-foreground">leaves {formatSimTime(trip.planned_dep)}</p>
                  </div>
                  <span aria-hidden className={cn('h-0.5 w-12 rounded-full', broken ? 'bg-incident' : 'bg-sage-light')} />
                  <div className="min-w-0 text-right">
                    <p className="truncate font-medium">{index.placeName(trip.destination)}</p>
                    <p className="text-xs text-muted-foreground">
                      arrives {formatSimTime(trip.planned_dep + trip.travel_min + trip.unload_min)}
                    </p>
                  </div>
                </div>
              ) : (
                <p className="mt-1 text-sm text-muted-foreground">No trips today: spare truck at {index.placeName(v.location)}.</p>
              )}
              {trips.length > 1 && <p className="mt-1 text-xs text-muted-foreground">+ {trips.length - 1} more trip later today</p>}
            </li>
          )
        })}
      </ul>
    </Card>
  )
}

function Status({ broken, hasTrip }: { broken: boolean; hasTrip: boolean }) {
  if (broken) {
    return (
      <span className="flex items-center gap-1 rounded-full bg-incident-soft px-2 py-0.5 text-xs font-medium text-incident">
        <CircleAlert aria-hidden className="size-3.5" /> Broken down
      </span>
    )
  }
  return (
    <span className="flex items-center gap-1 rounded-full bg-muted px-2 py-0.5 text-xs font-medium text-muted-foreground">
      <Clock aria-hidden className="size-3.5" /> {hasTrip ? 'Scheduled' : 'Spare'}
    </span>
  )
}
