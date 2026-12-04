import { Truck, TriangleAlert } from 'lucide-react'
import { cn } from '@/ui/utils'
import { truckType, type WorldIndex } from './labels'
import { formatSimTime } from '@/features/overview/demo'

/** The fleet from the world data: every truck, its type, where it is and the route it drives. */
export function FleetPanel({ world, highlight }: { world: WorldIndex | undefined; highlight?: string }) {
  if (!world) return null
  const routeOf = (truckId: string) => world.world.legs.find((l) => l.vehicle_id === truckId)
  return (
    <section aria-labelledby="fleet-h" className="h-fit rounded-md border border-border-strong bg-card">
      <h2 id="fleet-h" className="border-b border-border-strong bg-panel-header px-4 py-2 text-xs font-semibold tracking-wider uppercase">
        Semicolon Logistics fleet
      </h2>
      <ul className="divide-y divide-border">
        {world.world.vehicles.map((v) => {
          const route = routeOf(v.id)
          const down = v.id === highlight
          return (
            <li key={v.id} className={cn('flex items-start gap-3 px-4 py-2.5', down && 'bg-danger-soft')}>
              <Truck className={cn('mt-0.5 size-4 shrink-0', down ? 'text-danger' : 'text-muted-foreground')} aria-hidden />
              <div className="min-w-0 flex-1 text-sm">
                <p className="font-medium">
                  Truck {v.id}{' '}
                  <span className="font-normal text-muted-foreground">
                    · {truckType(v)} · {world.placeName(v.location)}
                  </span>
                </p>
                <p className="text-muted-foreground">
                  {route
                    ? `Drives ${world.placeName(route.origin)} → ${world.placeName(route.destination)} at ${formatSimTime(route.planned_dep)}`
                    : 'No route today'}
                </p>
              </div>
              {down && (
                <span className="inline-flex shrink-0 items-center gap-1 text-xs font-semibold text-danger">
                  <TriangleAlert className="size-3.5" aria-hidden /> Broken down
                </span>
              )}
            </li>
          )
        })}
      </ul>
    </section>
  )
}
