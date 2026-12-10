import { ArrowRight } from 'lucide-react'
import type { DemoStory } from '@/api/client'
import type { WorldIndex } from '@/features/guided/labels'
import { formatEur } from '@/features/trace/eventDisplay'
import { Card } from '@/ui/card'
import { Kpi } from '@/ui/kpi'
import { formatSimTime } from './demo'
import { OriginLine } from './OriginLine'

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
      actions={<OriginLine origin={story.recommended.origin} />}
    >
      <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-2xl font-semibold tracking-tight sm:text-3xl">
        <span className="text-incident">{formatEur(before.objective_eur)} at risk</span>
        <ArrowRight aria-label="becomes" className="size-6 text-muted-foreground" />
        <span className="text-primary">{formatEur(after.objective_eur)} with TRACE</span>
      </p>
      <div className="mt-6 grid gap-6 border-t border-border pt-5 sm:grid-cols-2 xl:grid-cols-4 xl:divide-x xl:divide-border">
        <Kpi
          frame="plain"
          label="Cost if nobody acts"
          value={formatEur(before.objective_eur)}
          tone="incident"
          explanation="Late and missed deliveries, if we only wait for the repair."
          more="The cost the simulation engine computes when no plan is applied: penalties for late deliveries and for deliveries that cannot be made."
        />
        <Kpi
          frame="plain"
          className="xl:pl-6"
          label="Cost with TRACE"
          value={formatEur(after.objective_eur)}
          badge={saved > 0 ? `${saved}% less` : undefined}
          tone="good"
          explanation="What the recommended plan costs, actions included."
          more="Action costs (moving a shipment, holding a departure, giving a trip to another truck) plus any penalties left."
        />
        <Kpi
          frame="plain"
          className="xl:pl-6"
          label="Deliveries on time"
          value={`${after.on_time} of ${shipments}`}
          explanation={`With TRACE. If nobody acts: ${before.on_time} of ${shipments}.`}
        />
        <Kpi
          frame="plain"
          className="xl:pl-6"
          label="Critical deliveries at risk"
          value={`${after.critical_breaches}`}
          tone={after.critical_breaches > 0 ? 'risk' : 'good'}
          explanation={`With TRACE. If nobody acts: ${before.critical_breaches}.`}
          more="Shipments marked critical (for example cold medicine for a clinic) that would arrive late or not at all."
        />
      </div>
    </Card>
  )
}
