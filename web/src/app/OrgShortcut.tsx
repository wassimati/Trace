import { Link, Navigate } from 'react-router'
import { ApiRequestError } from '@/api/client'
import { useCurrentOrg } from '@/features/account/useCurrentOrg'
import { ErrorState, LoadingState } from '@/ui/states'
import { useDocumentTitle } from '@/ui/useDocumentTitle'

/**
 * A menu item (Fleet, Shipments, Hubs, Report incident, Impact, Plans, Proof) that opens the
 * matching page of the organization the user works in: `to` is the path under
 * /account/orgs/<id>/. Without an organization it says where to create or join one.
 */
export function OrgShortcut({ title, to }: { title: string; to: string }) {
  useDocumentTitle(title)
  const { me, orgs, org, pending } = useCurrentOrg()
  if (pending) return <LoadingState label="Finding your organization…" />
  const error = me.error ?? orgs.error
  if (error)
    return (
      <div className="mx-auto max-w-3xl px-6 py-8">
        <ErrorState
          title="Could not load your organization"
          message={error.message}
          code={error instanceof ApiRequestError ? error.code : undefined}
          onRetry={() => void (me.isError ? me.refetch() : orgs.refetch())}
        />
      </div>
    )
  if (org) return <Navigate to={`/account/orgs/${org.org_id}/${to}`} replace />
  return (
    <div className="mx-auto max-w-3xl space-y-4 px-6 py-8">
      <h1 className="text-3xl font-semibold tracking-tight">{title}</h1>
      <p className="rounded-md border border-border-strong bg-card p-5">
        {title} belongs to an organization, and you are not in one yet.{' '}
        <Link to="/account" className="font-medium text-primary hover:underline">
          Create or join one in your account
        </Link>
        . To look around first, open the{' '}
        <Link to="/demo" className="font-medium text-primary hover:underline">
          demo
        </Link>
        .
      </p>
    </div>
  )
}
