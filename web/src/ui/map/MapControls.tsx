import { Expand, Minimize, Minus, Plus, Scan } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/ui/utils'

function ControlButton({ label, onClick, children }: { label: string; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      title={label}
      className="flex size-8 items-center justify-center text-muted-foreground transition-colors hover:bg-surface-2 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none focus-visible:ring-inset"
    >
      {children}
    </button>
  )
}

/** Zoom, fit-to-network and expand buttons, stacked at the map's top-right corner. */
export function MapControls({
  onZoomIn,
  onZoomOut,
  onFit,
  expanded,
  onToggleExpanded,
  className,
}: {
  onZoomIn: () => void
  onZoomOut: () => void
  onFit: () => void
  expanded?: boolean
  onToggleExpanded?: () => void
  className?: string
}) {
  return (
    <div className={cn('flex flex-col divide-y divide-border overflow-hidden rounded-lg border border-border bg-card shadow-card', className)}>
      <ControlButton label="Zoom in" onClick={onZoomIn}>
        <Plus aria-hidden className="size-4" />
      </ControlButton>
      <ControlButton label="Zoom out" onClick={onZoomOut}>
        <Minus aria-hidden className="size-4" />
      </ControlButton>
      <ControlButton label="Fit the whole network" onClick={onFit}>
        <Scan aria-hidden className="size-4" />
      </ControlButton>
      {onToggleExpanded && (
        <ControlButton label={expanded ? 'Close the large map' : 'Open a large map'} onClick={onToggleExpanded}>
          {expanded ? <Minimize aria-hidden className="size-4" /> : <Expand aria-hidden className="size-4" />}
        </ControlButton>
      )}
    </div>
  )
}
