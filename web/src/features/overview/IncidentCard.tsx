import { ArrowRight, CircleAlert, Clock, PackageX } from 'lucide-react'
import { Link } from 'react-router'
import type { DemoStory } from '@/api/client'
import type { ScenarioDetail } from '@/api/types'
import { affectedShipments } from '@/features/guided/story'
import { inSentence, type WorldIndex } from '@/features/guided/labels'
import { Card } from '@/ui/card'
import { Button } from '@/ui/primitives/button'
import { Skeleton } from '@/ui/skeleton'
import { DEMO_STATE, formatSimTime } from './demo'

/**
 * Live incident: what broke, when, for how long, and which deliveries suffer if nobody acts
 * (from the "do nothing" plan's engine results). One action: walk through it.
 */
export function IncidentCard({ story, baseline, index }: { story: DemoStory; baseline?: ScenarioDetail; index?: WorldIndex }) {
  const { incident } = story
  const hurt = affectedShipments(baseline)
  return (
    <Card
      title="Live incident"
      subtitle="What happened and what it puts at risk."
      actions={
        <span className="flex items-center gap-1 rounded-full bg-incident-soft px-2 py-0.5 text-xs font-medium text-incident">
          <span aria-hidden className="size-2 animate-pulse rounded-full bg-incident" /> Open
        </span>
      }
    >
      <div className="flex items-start gap-3">
        <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-incident-soft text-incident">
          <CircleAlert aria-hidden className="size-5" />
        </span>
        <div>
          <p className="font-medium first-letter:uppercase">{inSentence(incident.target_vehicle_id, index)} broke down</p>
          <p className="mt-0.5 flex items-center gap-1 text-sm text-muted-foreground">
            <Clock aria-hidden className="size-3.5" /> at {formatSimTime(incident.at)}, repair takes {incident.repair_min} min
          </p>
        </div>
      </div>
      <p className="mt-5 text-sm font-medium">If nobody acts</p>
      {baseline ? (
        hurt.length ? (
          <ul className="mt-2 space-y-2">
            {hurt.map((s) => (
              <li key={s.shipment_id} className="flex items-start gap-2 text-sm">
                <PackageX aria-hidden className="mt-0.5 size-4 shrink-0 text-warning" />
                <span className="first-letter:uppercase">
                  {inSentence(s.shipment_id, index)}{' '}
                  <span className="text-muted-foreground">
                    {s.status === 'UNFULFILLED' ? 'cannot be delivered today' : `arrives ${s.late_min} min late`}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-1 text-sm text-muted-foreground">Every delivery still arrives on time.</p>
        )
      ) : (
        <div className="mt-2 space-y-2">
          <Skeleton className="h-4 w-56" />
          <Skeleton className="h-4 w-48" />
        </div>
      )}
      <Button asChild className="mt-5">
        <Link to="/report" state={DEMO_STATE}>
          Walk through this incident <ArrowRight aria-hidden />
        </Link>
      </Button>
    </Card>
  )
}
