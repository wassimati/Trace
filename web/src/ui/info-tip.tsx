import { Info } from 'lucide-react'
import { Popover } from 'radix-ui'
import type { ReactNode } from 'react'
import { cn } from '@/ui/utils'

interface InfoTipProps {
  /** What the button explains, read by screen readers: "About <label>". */
  label: string
  children: ReactNode
  className?: string
}

/**
 * The "i" next to a label: the explanation stays hidden until asked for. A click (or tap, or
 * Enter) opens it, so it also works on touch screens, unlike a hover tooltip.
 */
export function InfoTip({ label, children, className }: InfoTipProps) {
  return (
    <Popover.Root>
      <Popover.Trigger
        aria-label={`About ${label}`}
        className={cn(
          'inline-flex size-5 shrink-0 items-center justify-center rounded-full text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none',
          className,
        )}
      >
        <Info aria-hidden className="size-4" />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          side="top"
          align="start"
          sideOffset={6}
          collisionPadding={12}
          className="z-50 max-w-xs rounded-md border border-border-strong bg-popover p-3 text-sm text-popover-foreground shadow-md"
        >
          {children}
          <Popover.Arrow className="fill-popover" />
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  )
}
