import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router'
import { ApiRequestError } from '@/api/client'
import { isPractice, SAMPLE, sampleName } from '@/api/practice'
import type { MembershipUpsert, MembershipView } from '@/api/types'
import { getMe, listMembers, listOrgs, putMember } from '@/api/v2'
import { Button } from '@/ui/primitives/button'
import { ErrorState, LoadingState } from '@/ui/states'
import { useDocumentTitle } from '@/ui/useDocumentTitle'
import { cn } from '@/ui/utils'
import { ME_KEY, ORGS_KEY } from './keys'
import { PracticeBanner } from './PracticeBanner'
import { PERMISSIONS, ROLE_PRESETS, VIEWER, permissionLabel, roleName } from './roles'
import { qk } from '@/api/queryKeys'

function presetOf(role: string | undefined): readonly string[] | undefined {
  return ROLE_PRESETS.find((r) => r.name === role)?.permissions
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

/**
 * Members of one organization (TEN-03, Aya 1). Role presets fill in permissions; the server
 * stores permissions and refuses any grant beyond the admin's own (the screen also greys out
 * what you cannot give, but the server is the one that decides).
 */
export function MembersPage() {
  const { orgId = '' } = useParams()
  useDocumentTitle('Members')
  const me = useQuery({ queryKey: ME_KEY, queryFn: ({ signal }) => getMe({ signal }), retry: false })
  const orgs = useQuery({ queryKey: ORGS_KEY, queryFn: ({ signal }) => listOrgs({ signal }), retry: false })
  const members = useQuery({
    queryKey: qk.v2.members(orgId),
    queryFn: ({ signal }) => listMembers(orgId, { signal }),
    retry: false,
  })
  const org = orgs.data?.find((o) => o.org_id === orgId)
  const mine = me.data?.memberships.find((m) => m.org_id === orgId)
  const [editing, setEditing] = useState<MembershipView | null>(null)
  const [saved, setSaved] = useState<string | null>(null)
  const practice = isPractice()

  return (
    <div className="mx-auto max-w-5xl space-y-8 px-6 py-8">
      <div>
        <Link to="/account" className="text-sm font-medium text-primary hover:underline">
          Back to your team
        </Link>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight">Members{org ? ` of ${org.name}` : ''}</h1>
        <p className="mt-2 max-w-3xl text-muted-foreground">
          Choose what each person may do. A role is a shortcut that ticks the right boxes; you can only give what
          you have yourself.
        </p>
      </div>
      {practice && <PracticeBanner>Pick a person below, check the role, and click "Save member".</PracticeBanner>}
      {(members.isPending || me.isPending) && <LoadingState label="Loading members…" />}
      {members.isError && <MembersError error={members.error} onRetry={() => void members.refetch()} />}
      {members.data && me.data && (
        <>
          <MembersTable members={members.data} myUserId={me.data.user_id} onEdit={setEditing} />
          {saved && (
            <p role="status" className="text-sm font-medium">
              {saved}
            </p>
          )}
          <MemberForm
            key={editing?.membership_id ?? `new-${members.data.length}`}
            orgId={orgId}
            myPermissions={mine?.permissions ?? []}
            editing={editing}
            members={members.data}
            practice={practice}
            onEdit={() => setSaved(null)}
            onSaved={(view) => {
              setSaved(`Saved. ${sampleName(view.user_id) ?? view.display_name ?? 'This person'} is now: ${roleName(view.permissions)}.`)
              setEditing(null)
            }}
            onDone={() => setEditing(null)}
          />
        </>
      )}
    </div>
  )
}

function MembersError({ error, onRetry }: { error: Error; onRetry: () => void }) {
  const status = error instanceof ApiRequestError ? error.status : 0
  if (status === 403) return <p>Only members who can "Manage members" see this list.</p>
  if (status === 404) return <p>This organization does not exist, or you are not a member of it.</p>
  if (status === 401) return <p>You are signed out. Go back to your team page to sign in.</p>
  return <ErrorState title="Members could not be loaded" message={error.message} onRetry={onRetry} />
}

function money(m: MembershipView['approval_limit']): string {
  if (!m) return 'Cannot approve' // D-85: no limit set = may not approve (server-enforced)
  return new Intl.NumberFormat('en-IE', { style: 'currency', currency: m.currency ?? 'EUR' }).format(
    m.amount_minor / 100,
  )
}

function MembersTable({
  members,
  myUserId,
  onEdit,
}: {
  members: MembershipView[]
  myUserId: string
  onEdit: (m: MembershipView) => void
}) {
  return (
    <section aria-labelledby="list-h" className="rounded-md border border-border-strong bg-card">
      <h2 id="list-h" className="border-b border-border-strong bg-panel-header px-5 py-3 text-lg font-semibold">
        {members.length} {members.length === 1 ? 'member' : 'members'}
      </h2>
      <table className="w-full text-sm">
        <thead className="text-left text-muted-foreground">
          <tr>
            <th className="px-5 py-2 font-medium">Person</th>
            <th className="px-5 py-2 font-medium">Role</th>
            <th className="px-5 py-2 font-medium">Sites</th>
            <th className="px-5 py-2 font-medium">Can approve up to</th>
            <th className="px-5 py-2" />
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {members.map((m) => {
            const me = m.user_id === myUserId
            return (
              <tr key={m.membership_id}>
                <td className="px-5 py-2">
                  {sampleName(m.user_id) ??
                    (m.display_name ? (
                      <span title={m.user_id}>{m.display_name}</span>
                    ) : (
                      <code title={m.user_id}>{m.user_id.slice(0, 8)}…</code>
                    ))}
                  {me && <span className="ml-2 text-muted-foreground">(you)</span>}
                </td>
                <td className="px-5 py-2">{roleName(m.permissions)}</td>
                <td className="px-5 py-2">{m.site_ids ? m.site_ids.join(', ') : 'All sites'}</td>
                <td className="px-5 py-2">{money(m.approval_limit)}</td>
                <td className="px-5 py-2 text-right">
                  {me ? (
                    <span className="text-muted-foreground">You cannot change yourself</span>
                  ) : (
                    <Button variant="outline" size="sm" onClick={() => onEdit(m)}>
                      Change
                    </Button>
                  )}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </section>
  )
}

function MemberForm({
  orgId,
  myPermissions,
  editing,
  members,
  practice,
  onEdit,
  onSaved,
  onDone,
}: {
  orgId: string
  myPermissions: string[]
  editing: MembershipView | null
  members: MembershipView[]
  practice: boolean
  onEdit: () => void
  onSaved: (view: MembershipView) => void
  onDone: () => void
}) {
  const queryClient = useQueryClient()
  const held = new Set(myPermissions)
  // Practice: offer the sample people who are not members yet, already filled in.
  const choices = practice && !editing ? SAMPLE.people.filter((p) => !members.some((m) => m.user_id === p.user_id)) : []
  const first = choices[0]
  const [userId, setUserId] = useState<string>(editing?.user_id ?? first?.user_id ?? '')
  const [perms, setPerms] = useState<Set<string>>(new Set(editing?.permissions ?? presetOf(first?.role) ?? VIEWER))
  const [sites, setSites] = useState(editing?.site_ids?.join(', ') ?? first?.sites.join(', ') ?? '')
  const [limit, setLimit] = useState(
    editing?.approval_limit ? String(editing.approval_limit.amount_minor / 100) : (first?.limit?.toString() ?? ''),
  )

  const pick = (id: string) => {
    const person = SAMPLE.people.find((p) => p.user_id === id)
    if (!person) return
    setUserId(person.user_id)
    setPerms(new Set(presetOf(person.role) ?? VIEWER))
    setSites(person.sites.join(', '))
    setLimit(person.limit?.toString() ?? '')
  }

  const save = useMutation({
    mutationFn: (body: MembershipUpsert) => putMember(orgId, body),
    onMutate: onEdit,
    onSuccess: (view) => {
      onSaved(view)
      void queryClient.invalidateQueries({ queryKey: qk.v2.members(orgId) })
    },
  })

  const validId = UUID.test(userId.trim())
  const limitValue = limit.trim() === '' ? null : Number(limit.replace(',', '.'))
  const validLimit = limitValue === null || (Number.isFinite(limitValue) && limitValue >= 0)

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (!validId || !validLimit) return
    const siteIds = sites
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)
    save.mutate({
      user_id: userId.trim(),
      permissions: PERMISSIONS.map((p) => p.id).filter((p) => perms.has(p)),
      site_ids: siteIds.length ? siteIds : null,
      approval_limit: limitValue === null ? null : { amount_minor: Math.round(limitValue * 100), currency: 'EUR' },
    })
  }

  const toggle = (id: string) =>
    setPerms((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })

  const refused = save.error instanceof ApiRequestError ? save.error : null
  const refusedPerms = Array.isArray(refused?.details.permissions) ? (refused.details.permissions as string[]) : []

  return (
    <section aria-labelledby="form-h" className="rounded-md border border-border-strong bg-card">
      <h2 id="form-h" className="border-b border-border-strong bg-panel-header px-5 py-3 text-lg font-semibold">
        {editing ? 'Change a member' : 'Add a member'}
      </h2>
      <form onSubmit={submit} className="space-y-5 p-5">
        {choices.length > 0 && (
          <label className="flex flex-col gap-1 text-sm font-medium">
            Person
            <select
              value={userId}
              onChange={(e) => pick(e.target.value)}
              className="h-9 rounded-md border border-input bg-background px-3 text-sm font-normal"
            >
              {choices.map((p) => (
                <option key={p.user_id} value={p.user_id}>
                  {p.name} (sample person)
                </option>
              ))}
            </select>
          </label>
        )}
        {practice && !editing && choices.length === 0 && (
          <p className="text-sm text-muted-foreground">All the sample people are in your team. Click "Change" to edit one.</p>
        )}
        <label className={cn('flex flex-col gap-1 text-sm font-medium', choices.length > 0 && 'sr-only')}>
          User ID
          <input
            value={userId}
            onChange={(e) => setUserId(e.target.value)}
            readOnly={editing !== null}
            placeholder="The ID shown on their “Your team” page"
            aria-invalid={userId !== '' && !validId}
            aria-describedby="user-id-hint"
            className="h-9 rounded-md border border-input bg-background px-3 font-mono text-sm font-normal"
          />
        </label>
        <p id="user-id-hint" className={cn('-mt-4 text-sm text-muted-foreground', choices.length > 0 && 'sr-only')}>
          The person signs in to TRACE once, then sends you the user ID shown on their "Your team" page.
        </p>

        <fieldset>
          <legend className="text-sm font-medium">Role</legend>
          <div className="mt-2 grid gap-2 sm:grid-cols-2">
            {ROLE_PRESETS.map((role) => {
              const allowed = role.permissions.every((p) => held.has(p))
              const active = roleName([...perms]) === role.name
              return (
                <button
                  key={role.name}
                  type="button"
                  disabled={!allowed}
                  aria-pressed={active}
                  onClick={() => setPerms(new Set(role.permissions))}
                  className={cn(
                    'rounded-md border px-3 py-2 text-left text-sm disabled:cursor-not-allowed disabled:opacity-50',
                    active ? 'border-primary bg-primary/10' : 'border-border hover:bg-muted',
                  )}
                >
                  <span className="font-medium">{role.name}</span>
                  <span className="block text-muted-foreground">
                    {allowed ? role.description : 'You cannot give this role: it includes things you cannot do.'}
                  </span>
                </button>
              )
            })}
          </div>
        </fieldset>

        <details>
          <summary className="cursor-pointer text-sm font-medium">
            Exactly what they may do ({perms.size} of {PERMISSIONS.length}, role: {roleName([...perms])})
          </summary>
          <div className="mt-3 grid gap-1 sm:grid-cols-2">
            {PERMISSIONS.map((p) => (
              <label key={p.id} className={cn('flex items-center gap-2 text-sm', !held.has(p.id) && 'opacity-50')}>
                <input
                  type="checkbox"
                  checked={perms.has(p.id)}
                  disabled={!held.has(p.id)}
                  onChange={() => toggle(p.id)}
                />
                {p.label}
              </label>
            ))}
          </div>
        </details>

        <div className="grid gap-4 sm:grid-cols-2">
          <label className="flex flex-col gap-1 text-sm font-medium">
            Sites
            <input
              value={sites}
              onChange={(e) => setSites(e.target.value)}
              placeholder="Empty = every site, or e.g. HUB-N, HUB-S"
              className="h-9 rounded-md border border-input bg-background px-3 text-sm font-normal"
            />
          </label>
          <label className="flex flex-col gap-1 text-sm font-medium">
            Can approve plans up to (€)
            <input
              value={limit}
              onChange={(e) => setLimit(e.target.value)}
              inputMode="decimal"
              placeholder="Empty = cannot approve plans"
              aria-invalid={!validLimit}
              className="h-9 rounded-md border border-input bg-background px-3 text-sm font-normal"
            />
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <Button type="submit" disabled={!validId || !validLimit || save.isPending}>
            Save member
          </Button>
          {editing && (
            <Button type="button" variant="outline" onClick={onDone}>
              Cancel
            </Button>
          )}
        </div>
        {save.isError && (
          <p role="alert" className="text-sm text-destructive">
            Not saved: {save.error.message}
            {refusedPerms.length > 0 && ` (${refusedPerms.map(permissionLabel).join(', ')})`}
          </p>
        )}
      </form>
    </section>
  )
}
