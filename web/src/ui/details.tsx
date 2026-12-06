import { ChevronRight } from 'lucide-react'
import { Collapsible } from 'radix-ui'
import { useState, type ReactNode } from 'react'
import { cn } from '@/ui/utils'

interface DetailsProps {
  /** Short label of what is inside, e.g. "Full table" or "How the cost is counted". */
  summary: string
  children: ReactNode
  /** Closed unless told otherwise: details are for whoever asks. */
  defaultOpen?: boolean
  className?: string
}

/** A folded section. Closed by default. */
export function Details({ summary, children, defaultOpen = false, className }: DetailsProps) {
  const [open, setOpen] = useState(defaultOpen)
  return (
    <Collapsible.Root open={open} onOpenChange={setOpen} className={cn('rounded-md border border-border', className)}>
      <Collapsible.Trigger className="flex w-full items-center gap-2 px-4 py-2.5 text-left text-sm font-medium hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
        <ChevronRight aria-hidden className={cn('size-4 text-muted-foreground transition-transform', open && 'rotate-90')} />
        {summary}
      </Collapsible.Trigger>
      <Collapsible.Content className="border-t border-border px-4 py-3">{children}</Collapsible.Content>
    </Collapsible.Root>
  )
}
