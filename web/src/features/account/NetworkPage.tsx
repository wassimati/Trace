import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Pencil, Plus, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import { ApiRequestError } from '@/api/client'
import { isPractice, recordId } from '@/api/practice'
import type { NetworkEntity, NetworkRecord } from '@/api/types'
import { createNetwork, deleteNetwork, getMe, listNetwork, listOrgs, replaceNetwork } from '@/api/v2'
import { Button } from '@/ui/primitives/button'
import { ErrorState, LoadingState } from '@/ui/states'
import { useDocumentTitle } from '@/ui/useDocumentTitle'
import { cn } from '@/ui/utils'
import { ME_KEY, ORGS_KEY } from './keys'
import { PracticeBanner } from './PracticeBanner'
import sample from './sampleNetwork.json'

type Data = Record<string, unknown>

/** Plain names and the columns worth showing for each kind of record. */
const KINDS: { entity: NetworkEntity; label: string; columns: [string, string][] }[] = [
  { entity: 'sites', label: 'Depots', columns: [['name', 'Name'], ['kind', 'Kind'], ['timezone', 'Time zone']] },
  { entity: 'vehicles', label: 'Trucks', columns: [['type', 'Type'], ['site_id', 'Depot'], ['capacity.pallets', 'Pallets']] },
  { entity: 'drivers', label: 'Drivers', columns: [['name', 'Name'], ['home_site_id', 'Depot'], ['shift_start', 'Shift starts (min)']] },
  { entity: 'lanes', label: 'Roads', columns: [['origin', 'From'], ['destination', 'To'], ['travel_min', 'Minutes'], ['distance_km', 'Km']] },
  { entity: 'legs', label: 'Trips', columns: [['origin', 'From'], ['destination', 'To'], ['vehicle_id', 'Truck'], ['driver_id', 'Driver']] },
  { entity: 'shipments', label: 'Shipments', columns: [['priority', 'Priority'], ['quantity.pallets', 'Pallets'], ['deadline', 'Deadline (min)']] },
]

function field(data: Data, path: string): string {
  const value = path.split('.').reduce<unknown>((v, k) => (v as Data | null)?.[k], data)
  if (value === null || value === undefined) return '—'
  return typeof value === 'object' ? JSON.stringify(value) : String(value)
}

/** A new record starts from the first sample record of its kind (shape only). */
function template(entity: NetworkEntity): Data {
  const first = (sample as unknown as Record<NetworkEntity, Data[]>)[entity][0] ?? {}
  return entity === 'lanes' ? { ...first } : { ...first, id: '' }
}

/**
 * The organization's network (TEN-04, Aya 1): depots, trucks, drivers, roads, trips and
 * shipments. Edits send the version you opened; if someone changed the record meanwhile the
 * server refuses (412) and you reload it. Full consistency is checked when a snapshot is made.
 */
export function NetworkPage() {
  const { orgId = '' } = useParams()
  useDocumentTitle('Network')
  // the tab is in the address (?tab=vehicles), so the Fleet, Shipments and Hubs menu items can open it
  const [params, setParams] = useSearchParams()
  const kind = KINDS.find((k) => k.entity === params.get('tab')) ?? KINDS[0]!
  const setKind = (k: (typeof KINDS)[number]) => setParams({ tab: k.entity }, { replace: true })
  const me = useQuery({ queryKey: ME_KEY, queryFn: ({ signal }) => getMe({ signal }), retry: false })
  const orgs = useQuery({ queryKey: ORGS_KEY, queryFn: ({ signal }) => listOrgs({ signal }), retry: false })
  const org = orgs.data?.find((o) => o.org_id === orgId)
  const canWrite = me.data?.memberships.find((m) => m.org_id === orgId)?.permissions.includes('network:write') ?? false

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-6 py-8">
      <div>
        <Link to="/account" className="text-sm font-medium text-primary hover:underline">
          Back to your team
        </Link>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight">Network{org ? ` of ${org.name}` : ''}</h1>
      </div>
      {isPractice() && <PracticeBanner>Your practice team starts with the demo network. Edit anything.</PracticeBanner>}
      <div role="tablist" aria-label="Kind of record" className="flex flex-wrap gap-1 border-b border-border">
        {KINDS.map((k) => (
          <button
            key={k.entity}
            role="tab"
            aria-selected={kind.entity === k.entity}
            onClick={() => setKind(k)}
            className={cn(
              '-mb-px border-b-2 px-4 py-2 text-sm font-medium',
              kind.entity === k.entity
                ? 'border-primary text-foreground'
                : 'border-transparent text-muted-foreground hover:text-foreground',
            )}
          >
            {k.label}
          </button>
        ))}
      </div>
      <RecordList key={kind.entity} orgId={orgId} kind={kind} canWrite={canWrite} />
    </div>
  )
}

function RecordList({ orgId, kind, canWrite }: { orgId: string; kind: (typeof KINDS)[number]; canWrite: boolean }) {
  const queryClient = useQueryClient()
  const key = ['v2', 'network', orgId, kind.entity]
  const list = useQuery({ queryKey: key, queryFn: ({ signal }) => listNetwork(orgId, kind.entity, { signal }), retry: false })
  const [editing, setEditing] = useState<NetworkRecord | 'new' | null>(null)
  const remove = useMutation({
    mutationFn: (r: NetworkRecord) => deleteNetwork(orgId, kind.entity, r.id, r.version),
    onSettled: () => void queryClient.invalidateQueries({ queryKey: key }),
  })

  if (list.isPending) return <LoadingState label="Loading…" />
  if (list.isError) {
    const status = list.error instanceof ApiRequestError ? list.error.status : 0
    if (status === 403) return <p>You cannot see the network of this organization.</p>
    return <ErrorState title="Could not load" message={list.error.message} onRetry={() => void list.refetch()} />
  }
  return (
    <section aria-label={kind.label} className="space-y-4">
      <div className="flex items-center justify-between">
        <p className="text-sm text-muted-foreground">
          {list.data.length} {kind.label.toLowerCase()}
        </p>
        {canWrite && (
          <Button size="sm" onClick={() => setEditing('new')}>
            <Plus aria-hidden /> Add
          </Button>
        )}
      </div>
      {editing && (
        <RecordForm
          key={editing === 'new' ? 'new' : `${editing.id}-${editing.version}`}
          orgId={orgId}
          entity={kind.entity}
          record={editing === 'new' ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null)
            void queryClient.invalidateQueries({ queryKey: key })
          }}
        />
      )}
      {remove.isError && (
        <p role="alert" className="text-sm text-destructive">
          Not deleted: {remove.error.message}
          {Array.isArray((remove.error as ApiRequestError).details?.used_by) &&
            ` (${((remove.error as ApiRequestError).details.used_by as string[]).join(', ')})`}
        </p>
      )}
      <div className="overflow-x-auto rounded-md border border-border-strong bg-card">
        <table className="w-full text-sm">
          <thead className="bg-panel-header text-left text-muted-foreground">
            <tr>
              <th className="px-4 py-2 font-medium">ID</th>
              {kind.columns.map(([, label]) => (
                <th key={label} className="px-4 py-2 font-medium">
                  {label}
                </th>
              ))}
              <th className="px-4 py-2" />
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {list.data.map((r) => (
              <tr key={r.id}>
                <td className="px-4 py-2 font-mono">{r.id}</td>
                {kind.columns.map(([path, label]) => (
                  <td key={label} className="px-4 py-2">
                    {field(r.data, path)}
                  </td>
                ))}
                <td className="px-4 py-2 text-right whitespace-nowrap">
                  {canWrite && (
                    <>
                      <Button variant="ghost" size="sm" aria-label={`Edit ${r.id}`} onClick={() => setEditing(r)}>
                        <Pencil aria-hidden />
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        aria-label={`Delete ${r.id}`}
                        disabled={remove.isPending}
                        onClick={() => remove.mutate(r)}
                      >
                        <Trash2 aria-hidden />
                      </Button>
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

/** One input per field: text/number/checkbox for simple values, JSON for nested ones. */
function RecordForm({
  orgId,
  entity,
  record,
  onClose,
  onSaved,
}: {
  orgId: string
  entity: NetworkEntity
  record: NetworkRecord | null
  onClose: () => void
  onSaved: () => void
}) {
  const start = record?.data ?? template(entity)
  const [values, setValues] = useState<Record<string, string | boolean>>(() =>
    Object.fromEntries(
      Object.entries(start).map(([k, v]) => [
        k,
        typeof v === 'boolean' ? v : v !== null && typeof v === 'object' ? JSON.stringify(v) : v == null ? '' : String(v),
      ]),
    ),
  )
  const [formError, setFormError] = useState<string | null>(null)

  const save = useMutation({
    mutationFn: (data: Data) => {
      const id = record?.id ?? recordId(entity, data)
      return record
        ? replaceNetwork(orgId, entity, id, data, record.version)
        : createNetwork(orgId, entity, id, data)
    },
    onSuccess: onSaved,
  })

  const submit = (e: FormEvent) => {
    e.preventDefault()
    setFormError(null)
    const data: Data = {}
    for (const [k, v] of Object.entries(values)) {
      const original = start[k]
      if (typeof v === 'boolean') data[k] = v
      else if (original !== null && typeof original === 'object') {
        try {
          data[k] = v.trim() === '' ? null : JSON.parse(v)
        } catch {
          setFormError(`"${k}" is not valid JSON`)
          return
        }
      } else if (typeof original === 'number') data[k] = v.trim() === '' ? null : Number(v)
      else data[k] = v === '' && original === null ? null : v
    }
    save.mutate(data)
  }

  const stale = save.error instanceof ApiRequestError && save.error.status === 412
  return (
    <form onSubmit={submit} className="space-y-4 rounded-md border border-border-strong bg-card p-5">
      <h2 className="text-lg font-semibold">{record ? `Edit ${record.id}` : 'Add a record'}</h2>
      <div className="grid gap-3 sm:grid-cols-2">
        {Object.entries(values).map(([k, v]) => (
          <label key={k} className="flex flex-col gap-1 text-sm font-medium">
            {k}
            {typeof v === 'boolean' ? (
              <input
                type="checkbox"
                checked={v}
                onChange={(e) => setValues((s) => ({ ...s, [k]: e.target.checked }))}
                className="size-4"
              />
            ) : (
              <input
                value={v}
                readOnly={record !== null && (k === 'id' || (entity === 'lanes' && (k === 'origin' || k === 'destination')))}
                onChange={(e) => setValues((s) => ({ ...s, [k]: e.target.value }))}
                className="h-9 rounded-md border border-input bg-background px-3 font-mono text-sm font-normal read-only:opacity-60"
              />
            )}
          </label>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" disabled={save.isPending}>
          Save
        </Button>
        <Button type="button" variant="outline" onClick={onClose}>
          Cancel
        </Button>
      </div>
      {formError && <p role="alert" className="text-sm text-destructive">{formError}</p>}
      {save.isError && (
        <p role="alert" className="text-sm text-destructive">
          {stale ? 'Someone changed this record while you were editing. Close and open it again.' : `Not saved: ${save.error.message}`}
        </p>
      )}
    </form>
  )
}
