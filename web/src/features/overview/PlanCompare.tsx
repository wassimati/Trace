import { ArrowRight, Award } from 'lucide-react'
import { Link } from 'react-router'
import type { DemoStory } from '@/api/client'
import type { ScenarioSummary } from '@/api/types'
import { formatEur } from '@/features/trace/eventDisplay'
import { Card } from '@/ui/card'
import { Button } from '@/ui/primitives/button'
import { cn } from '@/ui/utils'
import type { PlanKey } from './costTimeline'
import { PLAN_NAME } from './useOverview'

const BAR: Record<PlanKey, string> = { doNothing: 'bg-danger-fill', quickFix: 'bg-amber', trace: 'bg-primary' }

/**
 * The three plans side by side: cost (a bar scaled to the most expensive plan, with the number
 * written next to it) and deliveries on time. The recommended one says so in words.
 */
export function PlanCompare({ story }: { story: DemoStory }) {
  const rows: [PlanKey, ScenarioSummary][] = [['doNothing', story.baseline]]
  if (story.greedy) rows.push(['quickFix', story.greedy])
  rows.push(['trace', story.recommended])
  const max = Math.max(...rows.map(([, s]) => s.metrics.objective_eur), 1)
  const total = (s: ScenarioSummary) => s.metrics.on_time + s.metrics.late + s.metrics.unfulfilled

  return (
    <Card title="Plan comparison" subtitle="Cost of each plan, and deliveries on time.">
      <ul className="space-y-4">
        {rows.map(([key, s]) => (
          <li key={key}>
            <div className="flex items-center justify-between gap-2 text-sm">
              <span className={cn('flex items-center gap-1.5', key === 'trace' && 'font-semibold')}>
                {PLAN_NAME[key]}
                {key === 'trace' && (
                  <span className="flex items-center gap-1 rounded-full bg-primary-soft px-2 py-0.5 text-xs font-medium text-primary">
                    <Award aria-hidden className="size-3" /> Recommended
                  </span>
                )}
              </span>
              <span className="font-semibold tabular-nums">{formatEur(s.metrics.objective_eur)}</span>
            </div>
            <div aria-hidden className="mt-1.5 h-2 rounded-full bg-muted">
              <div className={cn('h-2 rounded-full', BAR[key])} style={{ width: `${Math.max((s.metrics.objective_eur / max) * 100, 2)}%` }} />
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              {s.metrics.on_time} of {total(s)} deliveries on time
            </p>
          </li>
        ))}
      </ul>
      <Button asChild variant="outline" className="mt-5">
        <Link to="/plans">
          Compare plans <ArrowRight aria-hidden />
        </Link>
      </Button>
    </Card>
  )
}
