import { Link } from 'react-router'
import { useDocumentTitle } from '@/ui/useDocumentTitle'

export function NotFound() {
  useDocumentTitle('Page not found')
  return (
    <div className="mx-auto max-w-5xl px-6 py-8">
      <h1 className="text-xl font-semibold">Page not found</h1>
      <Link to="/overview" className="mt-2 inline-block text-primary underline">
        Back to the overview
      </Link>
    </div>
  )
}
