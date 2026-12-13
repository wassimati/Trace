import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Building2, FlaskConical, LogIn, LogOut, UserPlus, UserRound, Users } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import { ApiRequestError } from '@/api/client'
import { addedBy, isPractice, practiceUserId, SAMPLE, sampleName } from '@/api/practice'
import type { Me, Organization } from '@/api/types'
import { createOrg, getMe, listOrgs, LOGIN_URL, logout } from '@/api/v2'
import { Button, buttonVariants } from '@/ui/primitives/button'
import { Page, PageHeader } from '@/ui/page-header'
import { ErrorState, LoadingState } from '@/ui/states'
import { useDocumentTitle } from '@/ui/useDocumentTitle'
import { ME_KEY, ORGS_KEY } from './keys'
import { PracticeBanner } from './PracticeBanner'
import { reachText } from './access'
import { roleName } from './roles'
import { qk } from '@/api/queryKeys'

/**
 * "Your team" (TEN-01, TEN-03, Aya 1): sign in, see who you are, your organizations, create one.
 * Outside practice mode every state is the server's real answer: not signed in (401), sign-in
 * not switched on (503), or the signed-in user. Practice mode (sample data, chosen by the
 * visitor) is always shown with a banner.
 */
export function AccountPage() {
  useDocumentTitle('Team & roles')
  const me = useQuery({
    queryKey: ME_KEY,
    queryFn: ({ signal }) => getMe({ signal }),
    retry: false,
  })
  const signInFirst = (useLocation().state as { signInFirst?: boolean } | null)?.signInFirst === true
  return (
    <Page narrow>
      <PageHeader
        title="Team & roles"
        lead="Sign in, create your team and choose what each person can do. Without an account you can watch the demo."
      />
      {signInFirst && me.isError && (
        <p
          role="status"
          className="rounded-lg border border-warning/30 bg-warning-soft px-4 py-3 text-[13px] text-warning"
        >
          Sign in first to use TRACE. No account? Try it with sample data, or watch the demo.
        </p>
      )}
      {me.data && isPractice() && (
        <PracticeBanner>
          {practiceUserId() === SAMPLE.me.user_id
            ? 'Try it: create the team, then click "Manage members" and add a person. Then switch person to see what they see.'
            : 'You see what this role sees. Switch person to sign in as someone else.'}
        </PracticeBanner>
      )}
      {me.isPending && <LoadingState label="Checking whether you are signed in…" />}
      {me.isError && <SignedOut error={me.error} onRetry={() => void me.refetch()} />}
      {me.data && <SignedIn me={me.data} />}
    </Page>
  )
}

const TRY_LINK = (
  <Link to="/signin" className={buttonVariants({ variant: 'outline' })}>
    <FlaskConical aria-hidden /> Try it with sample data
  </Link>
)

function SignedOut({ error, onRetry }: { error: Error; onRetry: () => void }) {
  const status = error instanceof ApiRequestError ? error.status : 0
  if (status === 401) {
    return (
      <section aria-labelledby="signin-h" className="rounded-card border border-border bg-card p-5 shadow-card sm:p-6">
        <h2 id="signin-h" className="text-[17px] font-semibold">
          You are not signed in
        </h2>
        <p className="mt-1.5 text-[13px] text-muted-foreground">
          Sign in with your account, or try it first with sample data.
        </p>
        <div className="mt-4 flex flex-wrap gap-3">
          <a href={LOGIN_URL} className={buttonVariants()}>
            <LogIn aria-hidden /> Sign in
          </a>
          {TRY_LINK}
        </div>
      </section>
    )
  }
  if (status === 503) {
    return (
      <section aria-labelledby="off-h" className="rounded-card border border-border bg-card p-5 shadow-card sm:p-6">
        <h2 id="off-h" className="text-[17px] font-semibold">
          Real accounts are not switched on here yet
        </h2>
        <p className="mt-1.5 text-[13px] text-muted-foreground">
          You can still see how it works: sign in, create a team and add people, all with sample data. Nothing is saved.
        </p>
        <div className="mt-4">{TRY_LINK}</div>
      </section>
    )
  }
  return (
    <div className="space-y-4">
      <ErrorState title="Your account could not be loaded" message={error.message} onRetry={onRetry} />
      {TRY_LINK}
    </div>
  )
}

function SignedIn({ me }: { me: Me }) {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const signOut = useMutation({
    mutationFn: logout,
    onSuccess: () => {
      navigate('/') // leave the signed-in area first, so nothing asks to sign in again
      queryClient.removeQueries({ queryKey: qk.v2.all })
    },
  })
  const [copied, setCopied] = useState(false)
  const copy = () => {
    void navigator.clipboard?.writeText(me.user_id).then(() => setCopied(true))
  }
  return (
    <>
      <section aria-labelledby="me-h" className="rounded-card border border-border bg-card p-5 shadow-card sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h2 id="me-h" className="flex items-center gap-3 text-[17px] font-semibold">
              <span className="flex size-10 items-center justify-center rounded-full bg-primary-soft text-primary">
                <UserRound className="size-5" aria-hidden />
              </span>
              Signed in as {me.display_name || 'you'}
            </h2>
            <p className="mt-4 text-[13px] text-muted-foreground">
              Your user ID (an admin needs it to add you to a team):
            </p>
            <p className="mt-1 flex flex-wrap items-center gap-2">
              <code
                className="rounded-md border border-border bg-surface-2 px-2 py-1 font-mono text-[12px]"
                data-testid="my-user-id"
              >
                {me.user_id}
              </code>
              <Button variant="outline" size="sm" onClick={copy}>
                {copied ? 'Copied' : 'Copy'}
              </Button>
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            {isPractice() && (
              <Link to="/signin" state={{ back: '/account' }} className={buttonVariants({ variant: 'outline' })}>
                <Users aria-hidden /> Switch person
              </Link>
            )}
            <Button variant="outline" onClick={() => signOut.mutate()} disabled={signOut.isPending}>
              <LogOut aria-hidden /> {isPractice() ? 'Leave practice' : 'Sign out'}
            </Button>
          </div>
        </div>
        {signOut.isError && (
          <p className="mt-3 text-sm text-destructive">Signing out failed: {signOut.error.message}</p>
        )}
      </section>
      <Organizations me={me} />
    </>
  )
}

function Organizations({ me }: { me: Me }) {
  const orgs = useQuery({
    queryKey: ORGS_KEY,
    queryFn: ({ signal }) => listOrgs({ signal }),
    retry: false,
  })
  const byOrg = new Map(me.memberships.map((m) => [m.org_id, m]))
  // Practice: who added this person, and where (the real API does not share names).
  const welcomes = isPractice()
    ? me.memberships.flatMap((m) => {
        const by = addedBy(m.membership_id)
        const org = orgs.data?.find((o) => o.org_id === m.org_id)
        return by && org ? [{ m, org, by: sampleName(by) ?? 'An admin' }] : []
      })
    : []
  const canCreate = !isPractice() || practiceUserId() === SAMPLE.me.user_id
  return (
    <section aria-labelledby="orgs-h" className="rounded-card border border-border bg-card shadow-card">
      <h2 id="orgs-h" className="px-5 pt-5 text-[15px] font-semibold sm:px-6">
        Your organizations
      </h2>
      <div className="space-y-5 p-5 text-[13px] sm:p-6">
        {orgs.isPending && <LoadingState label="Loading your organizations…" />}
        {orgs.isError && (
          <p className="text-destructive">Your organizations could not be loaded: {orgs.error.message}</p>
        )}
        {welcomes.map(({ m, org, by }) => (
          <p
            key={m.membership_id}
            role="status"
            className="flex items-start gap-2 rounded-lg border border-primary-border bg-primary-soft px-4 py-3 text-[13px]"
          >
            <UserPlus aria-hidden className="mt-0.5 size-4 shrink-0" />
            <span>
              <strong>
                {by} (Admin) added you to {org.name}
              </strong>{' '}
              as {roleName(m.permissions)}: {reachText(m)}. You work on the same network and plans as the rest of the
              team.
            </span>
          </p>
        ))}
        {orgs.data && orgs.data.length === 0 && (
          <p className="text-muted-foreground">
            {canCreate
              ? 'You are not in any organization yet. Create one below, or give your user ID to an admin of an existing one.'
              : 'You are not in any team yet. Ask an admin to add you: give them your user ID above. (Practice: switch to Dana, the admin, and add this person.)'}
          </p>
        )}
        {orgs.data && orgs.data.length > 0 && (
          <ul className="divide-y divide-border overflow-hidden rounded-lg border border-border">
            {orgs.data.map((org) => (
              <OrgRow key={org.org_id} org={org} membership={byOrg.get(org.org_id)} />
            ))}
          </ul>
        )}
        {canCreate ? (
          <CreateOrg />
        ) : (
          <p className="border-t border-border pt-5 text-sm text-muted-foreground">
            Only an admin creates an organization.
          </p>
        )}
      </div>
    </section>
  )
}

function OrgRow({ org, membership }: { org: Organization; membership?: Me['memberships'][number] }) {
  const permissions = membership?.permissions ?? []
  const admin = permissions.includes('member:admin')
  return (
    <li className="grid gap-x-6 gap-y-2 px-4 py-3 hover:bg-surface-2/60 md:grid-cols-[minmax(0,1fr)_auto] md:items-center">
      <span className="flex min-w-0 items-center gap-3">
        <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-graphite text-on-graphite">
          <Building2 className="size-4" aria-hidden />
        </span>
        <span className="min-w-0">
          <span className="flex flex-wrap items-center gap-2">
            <span className="font-medium">{org.name}</span>
            <span className="rounded-full border border-primary-border bg-primary-soft px-2 py-0.5 text-[11px] font-medium text-primary">
              Your role: {roleName(permissions)}
            </span>
          </span>
          {membership && <span className="block text-[12px] text-muted-foreground">{reachText(membership)}</span>}
        </span>
      </span>
      <span className="flex flex-wrap gap-x-4 gap-y-1 text-[13px]">
        {permissions.includes('network:read') && (
          <Link
            to={`/account/orgs/${encodeURIComponent(org.org_id)}/network`}
            className="font-medium text-primary hover:underline"
          >
            Network
          </Link>
        )}
        {(permissions.includes('import:run') || permissions.includes('snapshot:read')) && (
          <Link
            to={`/account/orgs/${encodeURIComponent(org.org_id)}/data`}
            className="font-medium text-primary hover:underline"
          >
            Data
          </Link>
        )}
        {(permissions.includes('decision:read') || permissions.includes('incident:report')) && (
          <Link
            to={`/account/orgs/${encodeURIComponent(org.org_id)}/decisions`}
            className="font-medium text-primary hover:underline"
          >
            Decisions
          </Link>
        )}
        {permissions.includes('analysis:read') && (
          <Link
            to={`/account/orgs/${encodeURIComponent(org.org_id)}/resilience`}
            className="font-medium text-primary hover:underline"
          >
            Resilience
          </Link>
        )}
        {admin ? (
          <Link
            to={`/account/orgs/${encodeURIComponent(org.org_id)}`}
            className="font-medium text-primary hover:underline"
          >
            Manage members
          </Link>
        ) : (
          <span className="text-muted-foreground">Only admins manage members</span>
        )}
      </span>
    </li>
  )
}

function CreateOrg() {
  const queryClient = useQueryClient()
  const [name, setName] = useState<string>(isPractice() ? SAMPLE.company : '')
  const create = useMutation({
    mutationFn: createOrg,
    onSuccess: () => {
      setName('')
      void queryClient.invalidateQueries({ queryKey: qk.v2.all })
    },
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (name.trim()) create.mutate(name.trim())
  }
  return (
    <form onSubmit={submit} className="flex flex-wrap items-end gap-3 border-t border-border pt-5">
      <label className="flex min-w-56 flex-1 flex-col gap-1 text-[13px] font-medium">
        New organization
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          maxLength={120}
          placeholder="e.g. Semicolon Logistics"
          className="h-9 rounded-lg border border-input bg-card px-3 text-[13px] font-normal focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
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
