import { lazy, Suspense } from 'react'
import { Skeleton } from '@/ui/skeleton'
import type { GeoMapProps } from './GeoMap'

const GeoMap = lazy(() => import('./GeoMap'))

/** The map renderer in its own chunk (maplibre-gl is large): pages without a map never load it. */
export function LazyGeoMap(props: GeoMapProps) {
  return (
    <Suspense fallback={<Skeleton className="size-full rounded-none" />}>
      <GeoMap {...props} />
    </Suspense>
  )
}
