import { ArrowRight } from 'lucide-react'
import type { ReactNode } from 'react'
import type { DemoStory } from '@/api/client'
import type { WorldIndex } from '@/features/guided/labels'
import { formatEur } from '@/features/trace/eventDisplay'
import { Card } from '@/ui/card'
import { Kpi } from '@/ui/kpi'
import { cn } from '@/ui/utils'
import { formatSimTime } from './demo'
import { OriginLine } from './OriginLine'

const ACCENT = {
  danger: 'before:bg-danger-fill',
  primary: 'before:bg-primary',
  info: 'before:bg-info-fill',
  warning: 'before:bg-amber',
} as const

/** One metric column with a thin coloured accent (Horizon KPI strip); the meaning stays in the text. */
function Accent({ tone, children }: { tone: keyof typeof ACCENT; children: ReactNode }) {
  return (
    <div
      className={cn(
        'relative min-w-0 px-4 py-2 before:absolute before:top-2.5 before:bottom-2.5 before:left-0 before:w-[3px] before:rounded-full sm:px-5',
        ACCENT[tone],
      )}
    >
      {children}
    </div>
  )
}

/**
 * The KPI strip: the end result first ("€3,300 at risk → €65 with TRACE"), then four numbers,
 * each with a label and a one-line explanation. Every figure is the demo run's (engine or
 * labelled fixture); the percentage is arithmetic on those two figures.
 */
export function OperationsSummary({ story, index }: { story: DemoStory; index?: WorldIndex }) {
  const before = story.baseline.metrics
  const after = story.recommended.metrics
  const shipments = before.on_time + before.late + before.unfulfilled
  const saved = before.objective_eur > 0 ? Math.round((1 - after.objective_eur / before.objective_eur) * 100) : 0
  const truck = story.incident.target_vehicle_id
  const place = index?.truck(truck)?.location
  return (
    <Card
      title="Today's disruption"
      subtitle={
        <>
          Truck {truck} broke down at {formatSimTime(story.incident.at)}
          {place && index ? ` at ${index.placeName(place)}` : ''}. Here is what it costs, and what TRACE saves.
        </>
      }
    >
      <div className="-mt-1 mb-3">
        <OriginLine origin={story.recommended.origin} />
      </div>
      <p className="figure flex flex-wrap items-center gap-x-3 gap-y-1 text-[22px] leading-8 font-semibold tracking-tight sm:text-[26px]">
        <span className="text-incident">{formatEur(before.objective_eur)} at risk</span>
        <ArrowRight aria-label="becomes" className="size-5 text-muted-foreground" />
        <span className="text-primary">{formatEur(after.objective_eur)} with TRACE</span>
      </p>
      <div className="-mx-4 mt-5 grid grid-cols-1 gap-y-2 border-t border-border pt-4 sm:-mx-5 sm:grid-cols-2 xl:grid-cols-4">
        <Accent tone="danger">
          <Kpi
            frame="plain"
            label="Cost if nobody acts"
            value={formatEur(before.objective_eur)}
            tone="incident"
            explanation="Late and missed deliveries, if we only wait for the repair."
            more="The cost the simulation engine computes when no plan is applied: penalties for late deliveries and for deliveries that cannot be made."
          />
        </Accent>
        <Accent tone="primary">
          <Kpi
            frame="plain"
            label="Cost with TRACE"
            value={formatEur(after.objective_eur)}
            badge={saved > 0 ? `${saved}% less` : undefined}
            tone="good"
            explanation="What the recommended plan costs, actions included."
            more="Action costs (moving a shipment, holding a departure, giving a trip to another truck) plus any penalties left."
          />
        </Accent>
        <Accent tone="info">
          <Kpi
            frame="plain"
            label="Deliveries on time"
            value={`${after.on_time} of ${shipments}`}
            explanation={`With TRACE. If nobody acts: ${before.on_time} of ${shipments}.`}
          />
        </Accent>
        <Accent tone="warning">
          <Kpi
            frame="plain"
            label="Critical deliveries at risk"
            value={`${after.critical_breaches}`}
            tone={after.critical_breaches > 0 ? 'risk' : 'good'}
            explanation={`With TRACE. If nobody acts: ${before.critical_breaches}.`}
            more="Shipments marked critical (for example cold medicine for a clinic) that would arrive late or not at all."
          />
        </Accent>
      </div>
    </Card>
  )
}
