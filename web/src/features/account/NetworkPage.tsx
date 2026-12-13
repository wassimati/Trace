import { useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import { Pencil, Plus, Trash2 } from 'lucide-react'
import { useMemo, useState, type FormEvent, type ReactNode } from 'react'
import { useParams, useSearchParams } from 'react-router'
import { ApiRequestError } from '@/api/client'
import { isPractice, recordId } from '@/api/practice'
import { qk } from '@/api/queryKeys'
import type { NetworkEntity, NetworkRecord } from '@/api/types'
import { createNetwork, deleteNetwork, getMe, listIncidents, listNetwork, listOrgs, replaceNetwork } from '@/api/v2'
import { MetricStrip, type Metric } from '@/ui/metric-strip'
import { Page, PageHeader } from '@/ui/page-header'
import { Button } from '@/ui/primitives/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/ui/primitives/table'
import { CardSkeleton, Skeleton } from '@/ui/skeleton'
import { ErrorState, LoadingState } from '@/ui/states'
import { useDocumentTitle } from '@/ui/useDocumentTitle'
import { cn } from '@/ui/utils'
import { OperationalMap } from '@/widgets/operational-map'
import { ME_KEY, ORGS_KEY } from './keys'
import { formatLocation, parseLocation } from './networkLocation'
import { PracticeBanner } from './PracticeBanner'
import sample from './sampleNetwork.json'

type Data = Record<string, unknown>

/** Plain names and the columns worth showing for each kind of record. */
const KINDS: { entity: NetworkEntity; label: string; columns: [string, string][] }[] = [
  { entity: 'sites', label: 'Depots', columns: [['name', 'Name'], ['kind', 'Kind'], ['timezone', 'Time zone'], ['location', 'Map position']] },
  { entity: 'vehicles', label: 'Trucks', columns: [['type', 'Type'], ['site_id', 'Depot'], ['capacity.pallets', 'Pallets']] },
  { entity: 'drivers', label: 'Drivers', columns: [['name', 'Name'], ['home_site_id', 'Depot'], ['shift_start', 'Shift starts (min)']] },
  { entity: 'lanes', label: 'Roads', columns: [['origin', 'From'], ['destination', 'To'], ['travel_min', 'Minutes'], ['distance_km', 'Km']] },
  { entity: 'legs', label: 'Trips', columns: [['origin', 'From'], ['destination', 'To'], ['vehicle_id', 'Truck'], ['driver_id', 'Driver']] },
  { entity: 'shipments', label: 'Shipments', columns: [['priority', 'Priority'], ['quantity.pallets', 'Pallets'], ['deadline', 'Deadline (min)']] },
]

function field(data: Data, path: string): string {
  if (path === 'location') return formatLocation(data.location)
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
  useDocumentTitle('Network & fleet')
  // the tab is in the address (?tab=vehicles), so the Fleet, Shipments and Hubs menu items can open it
  const [params, setParams] = useSearchParams()
  const kind = KINDS.find((k) => k.entity === params.get('tab')) ?? KINDS[0]!
  const setKind = (k: (typeof KINDS)[number]) => setParams({ tab: k.entity }, { replace: true })
  const me = useQuery({ queryKey: ME_KEY, queryFn: ({ signal }) => getMe({ signal }), retry: false })
  const orgs = useQuery({ queryKey: ORGS_KEY, queryFn: ({ signal }) => listOrgs({ signal }), retry: false })
  const org = orgs.data?.find((o) => o.org_id === orgId)
  const canWrite = me.data?.memberships.find((m) => m.org_id === orgId)?.permissions.includes('network:write') ?? false

  return (
    <Page>
      <PageHeader
        back={{ to: '/account', label: 'Back to your team' }}
        title="Network & fleet"
        lead={org ? `${org.name} · depots, trucks, drivers, roads, trips and shipments` : 'Depots, trucks, drivers, roads, trips and shipments'}
      />
      {isPractice() && <PracticeBanner>Your practice team starts with the demo network. Edit anything.</PracticeBanner>}
      <NetworkSummary orgId={orgId} />
      <div className="space-y-4">
        <div
          role="tablist"
          aria-label="Kind of record"
          className="relative inline-flex max-w-full gap-0.5 overflow-x-auto rounded-lg border border-border bg-surface-2 p-0.5"
        >
          {KINDS.map((k) => (
            <button
              key={k.entity}
              role="tab"
              aria-selected={kind.entity === k.entity}
              onClick={() => setKind(k)}
              className={cn(
                'shrink-0 rounded-md px-3 py-1.5 text-[13px] font-medium transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none',
                kind.entity === k.entity ? 'bg-card text-foreground shadow-card' : 'text-muted-foreground hover:text-foreground',
              )}
            >
              {k.label}
            </button>
          ))}
        </div>
        <RecordList key={kind.entity} orgId={orgId} kind={kind} canWrite={canWrite} />
      </div>
    </Page>
  )
}

/** Record counts and the map, from the same queries the tabs use (shared cache). */
function NetworkSummary({ orgId }: { orgId: string }) {
  const network = useQueries({
    queries: KINDS.map((k) => ({
      queryKey: qk.v2.networkEntity(orgId, k.entity),
      queryFn: ({ signal }: { signal: AbortSignal }) => listNetwork(orgId, k.entity, { signal }),
      retry: false,
    })),
  })
  const incidents = useQuery({ queryKey: qk.v2.incidents(orgId), queryFn: ({ signal }) => listIncidents(orgId, { signal }), retry: false })
  const q = (e: NetworkEntity) => network[KINDS.findIndex((k) => k.entity === e)]
  const [sites, lanes, vehicles, legs] = [q('sites')?.data, q('lanes')?.data, q('vehicles')?.data, q('legs')?.data]
  const incidentVehicles = useMemo(
    () =>
      new Set(
        (incidents.data ?? [])
          .map((i) => i.draft as { kind?: string; subject_id?: string })
          .filter((d) => d.kind === 'VEHICLE_BREAKDOWN' && d.subject_id)
          .map((d) => d.subject_id as string),
      ),
    [incidents.data],
  )
  const mapInput = useMemo(
    () => (sites && lanes && vehicles && legs ? { sites, lanes, vehicles, legs, incidentVehicles } : null),
    [sites, lanes, vehicles, legs, incidentVehicles],
  )
  const count = (e: NetworkEntity): ReactNode => {
    const x = q(e)
    if (!x || x.isError) return <span title="Could not be loaded">—</span>
    if (!x.data) return <Skeleton className="h-7 w-10" />
    return x.data.length
  }
  const ACCENT: Record<NetworkEntity, Metric['accent']> = {
    sites: 'neutral',
    vehicles: 'primary',
    drivers: 'teal',
    lanes: 'info',
    legs: 'warning',
    shipments: 'danger',
  }
  const metrics: Metric[] = KINDS.map((k) => ({ label: k.label, value: count(k.entity), accent: ACCENT[k.entity] }))
  const failed = network.find((x) => x.isError)

  return (
    <>
      <MetricStrip label="Records in your network" metrics={metrics} />
      {failed ? (
        <p role="alert" className="rounded-card border border-border bg-card p-4 text-[13px] text-destructive shadow-card">
          The map could not be drawn: {failed.error instanceof Error ? failed.error.message : 'unknown error'}
        </p>
      ) : mapInput ? (
        <OperationalMap input={mapInput} title="Network map" origin="Your network records" height="h-[380px] lg:h-[460px]" />
      ) : (
        <CardSkeleton label="Loading the network…" className="h-[380px]" />
      )}
    </>
  )
}

function RecordList({ orgId, kind, canWrite }: { orgId: string; kind: (typeof KINDS)[number]; canWrite: boolean }) {
  const queryClient = useQueryClient()
  const key = qk.v2.networkEntity(orgId, kind.entity)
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
        <p className="text-[13px] text-muted-foreground">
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
      <div className="rounded-card border border-border bg-card p-2 shadow-card">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>ID</TableHead>
              {kind.columns.map(([, label]) => (
                <TableHead key={label}>{label}</TableHead>
              ))}
              <TableHead>
                <span className="sr-only">Actions</span>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {list.data.map((r) => (
              <TableRow key={r.id}>
                <TableCell className="font-mono text-[12px]">{r.id}</TableCell>
                {kind.columns.map(([path, label]) => (
                  <TableCell key={label} className={cn(path === 'location' && 'font-mono text-[12px] text-muted-foreground')}>
                    {field(r.data, path)}
                  </TableCell>
                ))}
                <TableCell className="text-right whitespace-nowrap">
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
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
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
  const sites = entity === 'sites'
  const startLoc = (sites ? start.location : null) as { lat?: number; lon?: number } | null | undefined
  const [lat, setLat] = useState(startLoc?.lat !== undefined ? String(startLoc.lat) : '')
  const [lon, setLon] = useState(startLoc?.lon !== undefined ? String(startLoc.lon) : '')
  const [values, setValues] = useState<Record<string, string | boolean>>(() =>
    Object.fromEntries(
      Object.entries(start)
        .filter(([k]) => !(sites && k === 'location'))
        .map(([k, v]) => [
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
    if (sites) {
      const loc = parseLocation(lat, lon)
      if (!loc.ok) {
        setFormError(loc.error)
        return
      }
      // a full replace: leaving `location` out removes a position that was there
      if (loc.location) data.location = loc.location
    }
    save.mutate(data)
  }

  const stale = save.error instanceof ApiRequestError && save.error.status === 412
  return (
    <form onSubmit={submit} className="space-y-4 rounded-card border border-border bg-card p-5 shadow-card">
      <h2 className="text-[15px] font-semibold">{record ? `Edit ${record.id}` : 'Add a record'}</h2>
      <div className="grid gap-3 sm:grid-cols-2">
        {Object.entries(values).map(([k, v]) => (
          <label key={k} className="flex flex-col gap-1 text-[13px] font-medium">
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
                className="h-9 rounded-lg border border-input bg-background px-3 font-mono text-[13px] font-normal read-only:opacity-60 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
              />
            )}
          </label>
        ))}
      </div>
      {sites && (
        <fieldset className="space-y-2 rounded-lg border border-border bg-surface-2 p-3">
          <legend className="px-1 text-[13px] font-medium">Map position (optional)</legend>
          <p id="loc-hint" className="text-[12px] text-muted-foreground">
            Used only to draw the map. Leave empty if unknown.
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            {(
              [
                ['Latitude', lat, setLat, '-90 to 90'],
                ['Longitude', lon, setLon, '-180 to 180'],
              ] as const
            ).map(([label, v, set, range]) => (
              <label key={label} className="flex flex-col gap-1 text-[13px] font-medium">
                {label}
                <input
                  type="number"
                  step="any"
                  inputMode="decimal"
                  value={v}
                  placeholder={range}
                  aria-describedby="loc-hint"
                  onChange={(e) => set(e.target.value)}
                  className="h-9 rounded-lg border border-input bg-background px-3 font-mono text-[13px] font-normal focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                />
              </label>
            ))}
          </div>
        </fieldset>
      )}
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
