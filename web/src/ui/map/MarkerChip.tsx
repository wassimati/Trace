import { CircleAlert, MapPin, Truck, Warehouse } from 'lucide-react'
import { cn } from '@/ui/utils'
import { TONE_FILL } from './tones'
import type { MapMarkerSpec } from './types'

const ICON = { truck: Truck, hub: Warehouse, pin: MapPin, alert: CircleAlert }

/**
 * One marker: a vehicle disc with a white label chip above it, or a site pill (dark for hubs).
 * A real button: keyboard focusable, its accessible name is the full description.
 */
export function MarkerChip({ spec, selected, onSelect }: { spec: MapMarkerSpec; selected: boolean; onSelect: () => void }) {
  const Icon = ICON[spec.icon ?? (spec.shape === 'site' ? 'hub' : 'truck')]
  if (spec.shape === 'site') {
    const dark = spec.icon !== 'pin'
    return (
      <button
        type="button"
        onClick={onSelect}
        aria-pressed={selected}
        aria-label={spec.description}
        title={spec.description}
        className={cn(
          'relative flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[12px] font-medium whitespace-nowrap shadow-overlay transition-transform focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:outline-none',
          dark ? 'bg-graphite text-on-graphite' : 'border border-border bg-card text-foreground',
          selected && 'ring-2 ring-primary ring-offset-2',
        )}
      >
        <Icon aria-hidden className={cn('size-3.5', !dark && 'text-primary')} />
        {spec.label}
        <span
          aria-hidden
          className={cn(
            'absolute -bottom-1 left-1/2 size-2 -translate-x-1/2 rotate-45',
            dark ? 'bg-graphite' : 'border-r border-b border-border bg-card',
          )}
        />
      </button>
    )
  }
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={selected}
      aria-label={spec.description}
      title={spec.description}
      className="group flex flex-col items-center gap-1 focus-visible:outline-none"
    >
      <span
        className={cn(
          'rounded-md border border-border bg-card px-2 py-0.5 text-[11px] font-semibold whitespace-nowrap text-foreground shadow-overlay group-focus-visible:ring-2 group-focus-visible:ring-ring',
          selected && 'border-primary text-primary',
        )}
      >
        {spec.label}
      </span>
      <span
        className={cn(
          'flex size-6 items-center justify-center rounded-full text-white ring-2 ring-white shadow-overlay transition-transform group-hover:scale-110',
          TONE_FILL[spec.tone],
          selected && 'scale-115 ring-primary-border',
        )}
      >
        <Icon aria-hidden className="size-3.5" strokeWidth={2.4} />
      </span>
    </button>
  )
}
