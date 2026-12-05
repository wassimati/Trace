import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Building2, LogIn, LogOut, UserRound } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { ApiRequestError } from '@/api/client'
import type { Me, Organization } from '@/api/types'
import { createOrg, getMe, listOrgs, LOGIN_URL, logout } from '@/api/v2'
import { Button, buttonVariants } from '@/ui/primitives/button'
import { ErrorState, LoadingState } from '@/ui/states'
import { useDocumentTitle } from '@/ui/useDocumentTitle'
import { ME_KEY, ORGS_KEY } from './keys'
import { roleName } from './roles'


/**
 * "Your team" (TEN-01, TEN-03, Aya 1): sign in, see who you are, your organizations, create one.
 * Every state is the server's real answer: not signed in (401), sign-in not set up (503), or the
 * signed-in user. Nothing here is a fixture; the demo itself needs no account.
 */
export function AccountPage() {
  useDocumentTitle('Your team')
  const me = useQuery({ queryKey: ME_KEY, queryFn: ({ signal }) => getMe({ signal }), retry: false })
  return (
    <div className="mx-auto max-w-4xl space-y-8 px-6 py-8">
      <div>
        <h1 className="text-3xl font-semibold tracking-tight">Your team</h1>
        <p className="mt-2 max-w-3xl text-lg text-muted-foreground">
          Sign in to work with your own organization: your people, your network, your decisions. The demo and
          "Report a breakdown" work without an account.
        </p>
      </div>
      {me.isPending && <LoadingState label="Checking whether you are signed in…" />}
      {me.isError && <SignedOut error={me.error} onRetry={() => void me.refetch()} />}
      {me.data && <SignedIn me={me.data} />}
    </div>
  )
}

function SignedOut({ error, onRetry }: { error: Error; onRetry: () => void }) {
  const status = error instanceof ApiRequestError ? error.status : 0
  if (status === 401) {
    return (
      <section aria-labelledby="signin-h" className="rounded-md border border-border-strong bg-card p-6">
        <h2 id="signin-h" className="text-xl font-semibold">
          You are not signed in
        </h2>
        <p className="mt-2 text-muted-foreground">
          You will be sent to your organization's login page, then straight back here.
        </p>
        <a href={LOGIN_URL} className={buttonVariants({ className: 'mt-4' })}>
          <LogIn aria-hidden /> Sign in
        </a>
      </section>
    )
  }
  if (status === 503) {
    return (
      <section aria-labelledby="off-h" className="rounded-md border border-border-strong bg-card p-6">
        <h2 id="off-h" className="text-xl font-semibold">
          Sign-in is not set up on this server
        </h2>
        <p className="mt-2">{error.message}</p>
        <p className="mt-2 text-muted-foreground">
          Accounts need the team platform (PostgreSQL) and a login provider. The setup is described in
          docs/identity-local.md. Everything else in TRACE works without an account.
        </p>
      </section>
    )
  }
  return <ErrorState title="Your account could not be loaded" message={error.message} onRetry={onRetry} />
}

function SignedIn({ me }: { me: Me }) {
  const queryClient = useQueryClient()
  const signOut = useMutation({
    mutationFn: logout,
    onSuccess: () => void queryClient.resetQueries({ queryKey: ['v2'] }),
  })
  const [copied, setCopied] = useState(false)
  const copy = () => {
    void navigator.clipboard?.writeText(me.user_id).then(() => setCopied(true))
  }
  return (
    <>
      <section aria-labelledby="me-h" className="rounded-md border border-border-strong bg-card p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h2 id="me-h" className="flex items-center gap-2 text-xl font-semibold">
              <UserRound className="size-5" aria-hidden />
              Signed in as {me.display_name || 'you'}
            </h2>
            <p className="mt-3 text-sm text-muted-foreground">Your user ID (an admin needs it to add you to a team):</p>
            <p className="mt-1 flex flex-wrap items-center gap-2">
              <code className="rounded bg-muted px-2 py-1 text-sm" data-testid="my-user-id">
                {me.user_id}
              </code>
              <Button variant="outline" size="sm" onClick={copy}>
                {copied ? 'Copied' : 'Copy'}
              </Button>
            </p>
          </div>
          <Button variant="outline" onClick={() => signOut.mutate()} disabled={signOut.isPending}>
            <LogOut aria-hidden /> Sign out
          </Button>
        </div>
        {signOut.isError && <p className="mt-3 text-sm text-destructive">Signing out failed: {signOut.error.message}</p>}
      </section>
      <Organizations me={me} />
    </>
  )
}

function Organizations({ me }: { me: Me }) {
  const orgs = useQuery({ queryKey: ORGS_KEY, queryFn: ({ signal }) => listOrgs({ signal }), retry: false })
  const byOrg = new Map(me.memberships.map((m) => [m.org_id, m]))
  return (
    <section aria-labelledby="orgs-h" className="rounded-md border border-border-strong bg-card">
      <h2 id="orgs-h" className="border-b border-border-strong bg-panel-header px-6 py-3 text-lg font-semibold">
        Your organizations
      </h2>
      <div className="space-y-5 p-6">
        {orgs.isPending && <LoadingState label="Loading your organizations…" />}
        {orgs.isError && <p className="text-destructive">Your organizations could not be loaded: {orgs.error.message}</p>}
        {orgs.data && orgs.data.length === 0 && (
          <p className="text-muted-foreground">
            You are not in any organization yet. Create one below, or give your user ID to an admin of an existing one.
          </p>
        )}
        {orgs.data && orgs.data.length > 0 && (
          <ul className="divide-y divide-border rounded-md border border-border">
            {orgs.data.map((org) => (
              <OrgRow key={org.org_id} org={org} permissions={byOrg.get(org.org_id)?.permissions ?? []} />
            ))}
          </ul>
        )}
        <CreateOrg />
      </div>
    </section>
  )
}

function OrgRow({ org, permissions }: { org: Organization; permissions: string[] }) {
  const admin = permissions.includes('member:admin')
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
      <span className="flex items-center gap-2">
        <Building2 className="size-4 text-muted-foreground" aria-hidden />
        <span className="font-medium">{org.name}</span>
        <span className="rounded bg-muted px-2 py-0.5 text-xs">Your role: {roleName(permissions)}</span>
      </span>
      {admin ? (
        <Link
          to={`/account/orgs/${encodeURIComponent(org.org_id)}`}
          className="text-sm font-medium text-primary hover:underline"
        >
          Manage members
        </Link>
      ) : (
        <span className="text-sm text-muted-foreground">Only admins manage members</span>
      )}
    </li>
  )
}

function CreateOrg() {
  const queryClient = useQueryClient()
  const [name, setName] = useState('')
  const create = useMutation({
    mutationFn: createOrg,
    onSuccess: () => {
      setName('')
      void queryClient.invalidateQueries({ queryKey: ['v2'] })
    },
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (name.trim()) create.mutate(name.trim())
  }
  return (
    <form onSubmit={submit} className="flex flex-wrap items-end gap-3 border-t border-border pt-5">
      <label className="flex min-w-64 flex-1 flex-col gap-1 text-sm font-medium">
        New organization
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          maxLength={120}
          placeholder="e.g. Semicolon Logistics"
          className="h-9 rounded-md border border-input bg-background px-3 text-sm font-normal"
        />
      </label>
      <Button type="submit" disabled={!name.trim() || create.isPending}>
        Create organization
      </Button>
      {create.isError && <p className="w-full text-sm text-destructive">Not created: {create.error.message}</p>}
      {create.isSuccess && (
        <p role="status" className="w-full text-sm">
          Created "{create.data.name}". You are its admin.
        </p>
      )}
    </form>
  )
}
