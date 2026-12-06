import { ArrowRight, Hammer } from 'lucide-react'
import { Link } from 'react-router'
import { Card } from '@/ui/card'
import { Button } from '@/ui/primitives/button'
import { useDocumentTitle } from '@/ui/useDocumentTitle'

/**
 * TEMPORARY (UI rebuild, phase 1): the routes of the new screens exist, their content comes
 * in later phases. Until then this page says so and links to the screen that does the job
 * today. Removed in phase 6.
 */
export function RebuildPlaceholder({ title, today }: { title: string; today: { label: string; to: string } }) {
  useDocumentTitle(title)
  return (
    <div className="mx-auto max-w-3xl px-6 py-10">
      <h1 className="text-2xl font-semibold">{title}</h1>
      <Card className="mt-6">
        <div className="flex items-start gap-4">
          <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-sage-light text-graphite">
            <Hammer aria-hidden className="size-5" />
          </span>
          <div>
            <p className="font-medium">This screen is being rebuilt.</p>
            <p className="mt-1 text-sm text-muted-foreground">Until it is ready, the current screen does the same job.</p>
            <Button asChild className="mt-4" variant="outline">
              <Link to={today.to}>
                {today.label} <ArrowRight aria-hidden />
              </Link>
            </Button>
          </div>
        </div>
      </Card>
    </div>
  )
}
