import { FlaskConical } from 'lucide-react'
import type { ReactNode } from 'react'

/** Shown on every screen while practice mode (sample data, nothing saved) is on. */
export function PracticeBanner({ children }: { children: ReactNode }) {
  return (
    <p
      role="status"
      className="flex items-start gap-2 rounded-md border border-warning/40 bg-warning-soft px-4 py-3 text-sm text-warning"
    >
      <FlaskConical className="mt-0.5 size-4 shrink-0" aria-hidden />
      <span>
        <strong>Practice with sample data.</strong> Nothing is saved and no real account exists. {children}
      </span>
    </p>
  )
}
