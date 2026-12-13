import { Compass } from 'lucide-react'
import { Link } from 'react-router'
import { buttonVariants } from '@/ui/primitives/button'
import { useDocumentTitle } from '@/ui/useDocumentTitle'

export function NotFound() {
  useDocumentTitle('Page not found')
  return (
    <div className="mx-auto flex max-w-md flex-col items-center px-4 py-16 text-center sm:py-24">
      <span className="flex size-12 items-center justify-center rounded-full bg-primary-soft text-primary">
        <Compass aria-hidden className="size-6" />
      </span>
      <h1 className="mt-5 text-[22px] leading-tight font-semibold tracking-tight">Page not found</h1>
      <p className="mt-2 text-[13px] text-muted-foreground">
        This address does not lead to a page in TRACE. It may have moved, or the link is incomplete.
      </p>
      <Link to="/overview" className={buttonVariants({ className: 'mt-6 h-10' })}>
        Back to the overview
      </Link>
    </div>
  )
}
