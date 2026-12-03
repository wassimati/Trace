import { Link } from 'react-router'

export function NotFound() {
  return (
    <div className="mx-auto max-w-5xl px-6 py-8">
      <h1 className="text-xl font-semibold">Page not found</h1>
      <Link to="/" className="mt-2 inline-block text-primary underline">
        Back to overview
      </Link>
    </div>
  )
}
