import { Link } from 'react-router'

export function NotFound() {
  return (
    <div>
      <h1 className="text-xl font-semibold">Page not found</h1>
      <Link to="/" className="mt-2 inline-block text-primary underline">
        Back to overview
      </Link>
    </div>
  )
}
