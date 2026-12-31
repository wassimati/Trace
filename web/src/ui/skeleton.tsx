import { cn } from '@/ui/utils'

/** Grey placeholder block while data loads. Decorative: the region says "Loading…" itself. */
export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn('animate-pulse rounded-lg bg-muted', className)} />
}

/** A card-sized loading placeholder with a screen-reader status. */
export function CardSkeleton({ label, className }: { label: string; className?: string }) {
  return (
    <div role="status" aria-live="polite" className={cn('rounded-card border border-border bg-card p-5 shadow-card', className)}>
      <span className="sr-only">{label}</span>
      <Skeleton className="h-4 w-40" />
      <Skeleton className="mt-3 h-3 w-64" />
      <Skeleton className="mt-6 h-32 w-full" />
    </div>
  )
}
