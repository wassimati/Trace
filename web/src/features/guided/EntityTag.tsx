import { MapPin, Package, Route, Truck, UserRound, type LucideIcon } from 'lucide-react'
import { cn } from '@/ui/utils'
import { labelFor, type EntityKind, type WorldIndex } from './labels'

export const ENTITY_ICON: Record<EntityKind, LucideIcon> = {
  truck: Truck,
  route: Route,
  shipment: Package,
  place: MapPin,
  driver: UserRound,
  unknown: Package,
}

/** An entity with its icon, its labelled id ("Truck T-07") and, optionally, its detail line. */
export function EntityTag({
  id,
  world,
  showDetail = true,
  className,
}: {
  id: string
  world: WorldIndex | undefined
  showDetail?: boolean
  className?: string
}) {
  const label = labelFor(id, world)
  const Icon = ENTITY_ICON[label.kind]
  return (
    <span className={cn('inline-flex min-w-0 items-start gap-2', className)}>
      <Icon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
      <span className="min-w-0">
        <span className="block font-medium">{label.title}</span>
        {showDetail && label.detail && <span className="block text-[13px] text-muted-foreground">{label.detail}</span>}
      </span>
    </span>
  )
}
