import { cn } from '@/ui/utils'
import { TONE_FILL } from './tones'
import type { MapLegendItem } from './types'

/**
 * Legend strip of the map. Each item is a toggle (aria-pressed) that shows or
 * hides its group; the count is in text, the colour only repeats it.
 */
export function MapLegend({
  items,
  hidden,
  onToggle,
  className,
}: {
  items: MapLegendItem[]
  hidden: ReadonlySet<string>
  onToggle?: (group: string) => void
  className?: string
}) {
  if (!items.length) return null
  return (
    <div role="group" aria-label="Map legend and filters" className={cn('flex flex-wrap gap-1', className)}>
      {items.map((item) => {
        const off = hidden.has(item.group)
        return (
          <button
            key={item.group}
            type="button"
            aria-pressed={!off}
            disabled={!onToggle}
            onClick={() => onToggle?.(item.group)}
            className={cn(
              'flex items-center gap-1.5 rounded-md border border-transparent px-2.5 py-1 text-[12px] whitespace-nowrap transition-colors hover:border-border hover:bg-surface-2 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none disabled:cursor-default',
              off ? 'text-subtle-foreground line-through' : 'text-foreground',
            )}
          >
            <span aria-hidden className={cn('size-2 shrink-0 rounded-full', TONE_FILL[item.tone], off && 'opacity-40')} />
            {item.label}
            {item.count !== undefined && <span className="figure text-muted-foreground">{item.count}</span>}
          </button>
        )
      })}
    </div>
  )
}
