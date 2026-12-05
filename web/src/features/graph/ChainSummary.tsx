import { ChevronRight, OctagonExclamationPoint } from 'lucide-react'
import { cn } from '@/ui/utils'
import { plainLabel } from './kinds'
import { storySteps, type ChainStory, type StoryTone } from './story'

const TONE: Record<StoryTone, string> = {
  danger: 'border-danger bg-danger-soft text-danger',
  warning: 'border-warning bg-warning-soft text-warning',
  success: 'border-success bg-success-soft text-success',
  info: 'border-info border-dashed bg-card text-info',
}

/**
 * One-line caption above the graph: where the disruption started → what it reached.
 * Reads the same view as the canvas, so it follows the active scenario and the replay cursor.
 */
export function ChainSummary({ story }: { story: ChainStory }) {
  if (!story.hasChain) return null
  const steps = storySteps(story)
  return (
    <ol aria-label="Chain reaction summary" className="flex flex-wrap items-center gap-1.5 text-xs" data-testid="chain-summary">
      {story.roots.map((r) => (
        <li key={r.id} className="flex items-center gap-1.5">
          <span className="inline-flex items-center gap-1 rounded-full border border-danger bg-danger px-2 py-0.5 font-semibold text-white">
            <OctagonExclamationPoint className="size-3.5" aria-hidden />
            Started here: {plainLabel(r)}
          </span>
        </li>
      ))}
      {steps.map((s) => (
        <li key={s.text} className="flex items-center gap-1.5">
          <ChevronRight className="size-3.5 text-muted-foreground" aria-hidden />
          <span className={cn('rounded-full border px-2 py-0.5 font-medium', TONE[s.tone])}>{s.text}</span>
        </li>
      ))}
      {story.roots.length > 0 && steps.length === 0 && (
        <li className="flex items-center gap-1.5 text-muted-foreground">
          <ChevronRight className="size-3.5" aria-hidden />
          nothing else is affected
        </li>
      )}
    </ol>
  )
}
