import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CircleAlert, CircleCheck, Hammer, TriangleAlert, Upload } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useParams } from 'react-router'
import { isPractice, practiceApi } from '@/api/practice'
import type { ImportValidationReport, NetworkEntity } from '@/api/types'
import {
  activateSnapshot,
  compileSnapshot,
  getMe,
  listOrgs,
  listSnapshots,
  uploadImport,
  validateSnapshot,
  waitForImport,
} from '@/api/v2'
import { ApiRequestError } from '@/api/client'
import { OutsideData } from './OutsideData'
import { Card } from '@/ui/card'
import { Page, PageHeader } from '@/ui/page-header'
import { Button } from '@/ui/primitives/button'
import { ErrorState, LoadingState } from '@/ui/states'
import { useDocumentTitle } from '@/ui/useDocumentTitle'
import { cn } from '@/ui/utils'
import { ME_KEY, ORGS_KEY } from './keys'
import { PracticeBanner } from './PracticeBanner'
import { qk } from '@/api/queryKeys'

/** Plain words for the validator's stable codes (backend/app/domain/v2/validation.py). */
const PROBLEM: Record<string, string> = {
  SCHEMA_INVALID: 'A value has the wrong format',
  DUPLICATE_ID: 'The same ID is used twice',
  DUPLICATE_LANE: 'The same road is listed twice',
  UNKNOWN_REFERENCE: 'Points to something that does not exist',
  WINDOW_INVERTED: 'A time window ends before it starts',
  REEFER_REQUIRED: 'Cold goods on a truck without a fridge',
  CAPACITY_EXCEEDED: 'More pallets than the truck can carry',
  TRAVEL_MISMATCH: 'Travel time differs from the road',
  ROUTE_BROKEN: "A shipment's trips do not connect",
  MISSING_LANE: 'No road between two places',
  LEG_SAME_ENDS: 'A trip starts and ends at the same place',
  LEG_SHIPMENT_MISMATCH: 'Trips and shipments disagree',
  LOADING_BEFORE_EPOCH: 'Loading starts before the day begins',
  BEYOND_HORIZON: 'Happens after the planning day ends',
  DEADHEAD_WITH_SHIPMENTS: 'An empty trip carries shipments',
}

const KINDS: [NetworkEntity, string][] = [
  ['sites', 'Depots'],
  ['vehicles', 'Trucks'],
  ['drivers', 'Drivers'],
  ['lanes', 'Roads'],
  ['legs', 'Trips'],
  ['shipments', 'Shipments'],
]

/**
 * Data of one organization (TEN-05, TEN-06, Aya 1): import a file, see every problem the
 * validator finds, and switch on a snapshot (the version of the network analyses run on).
 */
export function DataPage() {
  const { orgId = '' } = useParams()
  useDocumentTitle('Data')
  const me = useQuery({ queryKey: ME_KEY, queryFn: ({ signal }) => getMe({ signal }), retry: false })
  const orgs = useQuery({ queryKey: ORGS_KEY, queryFn: ({ signal }) => listOrgs({ signal }), retry: false })
  const org = orgs.data?.find((o) => o.org_id === orgId)
  const perms = me.data?.memberships.find((m) => m.org_id === orgId)?.permissions ?? []
  const [report, setReport] = useState<{ report: ImportValidationReport; checkOnly: boolean } | null>(null)

  return (
    <Page>
      <PageHeader
        back={{ to: '/account', label: 'Back to your team' }}
        title="Data"
        lead={org ? `${org.name} · imports, snapshots and outside data` : 'Imports, snapshots and outside data'}
      />
      {isPractice() && <PracticeBanner>Pick a sample file. The results are the real checker's saved answers.</PracticeBanner>}
      <div className="grid items-start gap-5 xl:grid-cols-12">
        <div className="space-y-5 xl:col-span-7">
          {perms.includes('import:run') && <ImportBox orgId={orgId} onReport={(r, checkOnly) => setReport({ report: r, checkOnly })} />}
          {report && <Report report={report.report} checkOnly={report.checkOnly} />}
          <Snapshots orgId={orgId} canActivate={perms.includes('snapshot:activate')} />
        </div>
        {!isPractice() && (
          <div className="xl:col-span-5">
            <OutsideData orgId={orgId} canSeeProviders={perms.includes('integration:admin')} canSeePrices={perms.includes('network:read')} />
          </div>
        )}
      </div>
    </Page>
  )
}

function ImportBox({
  orgId,
  onReport,
}: {
  orgId: string
  onReport: (r: ImportValidationReport, checkOnly: boolean) => void
}) {
  const queryClient = useQueryClient()
  const [file, setFile] = useState<File | null>(null)
  const [entity, setEntity] = useState<NetworkEntity>('vehicles')
  const done = (r: ImportValidationReport) => {
    onReport(r, false)
    void queryClient.invalidateQueries({ queryKey: qk.v2.snapshots(orgId) })
    void queryClient.invalidateQueries({ queryKey: qk.v2.network(orgId) })
  }
  const run = useMutation({
    mutationFn: async () => waitForImport(orgId, await uploadImport(orgId, file!, entity)),
    onSuccess: done,
  })
  // A whole-network JSON file can be checked first without saving anything (PLT-02 validate).
  const check = useMutation({
    mutationFn: async () => {
      let doc: unknown
      try {
        doc = JSON.parse(await file!.text())
      } catch {
        throw new ApiRequestError(422, 'SCHEMA_INVALID', 'This is not a JSON file: check it is the whole-network export.')
      }
      return validateSnapshot(orgId, doc)
    },
    onSuccess: (r) => onReport(r, true),
  })
  const csv = file?.name.toLowerCase().endsWith('.csv') ?? false
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (file) run.mutate()
  }

  return (
    <Card title="Import a file" subtitle="Every problem the checker finds is listed. Nothing is saved until the file is good.">
      {isPractice() ? (
        <div className="flex flex-wrap gap-3">
          <Button onClick={() => done(practiceApi.sampleImport(orgId, 'demo_mini'))}>Sample: a good file</Button>
          <Button variant="outline" onClick={() => done(practiceApi.sampleImport(orgId, 'invalid'))}>
            Sample: a file with mistakes
          </Button>
        </div>
      ) : (
        <form onSubmit={submit} className="flex flex-wrap items-end gap-3">
          <label className="flex min-w-0 flex-col gap-1.5 rounded-lg border border-dashed border-border-strong bg-surface-2 p-3 text-[13px] font-medium">
            File (JSON = whole network, CSV = one kind)
            <input
              type="file"
              accept=".json,.csv,application/json,text/csv"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              className="max-w-full text-[13px] font-normal text-muted-foreground file:mr-3 file:h-9 file:cursor-pointer file:rounded-lg file:border file:border-border-strong file:bg-card file:px-3 file:text-[13px] file:font-medium file:text-foreground hover:file:bg-surface-2"
            />
          </label>
          {csv && (
            <label className="flex flex-col gap-1 text-[13px] font-medium">
              What is in it
              <select
                value={entity}
                onChange={(e) => setEntity(e.target.value as NetworkEntity)}
                className="h-9 rounded-lg border border-input bg-background px-3 text-[13px] font-normal"
              >
                {KINDS.map(([k, label]) => (
                  <option key={k} value={k}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
          )}
          {file && !csv && (
            <Button type="button" variant="outline" disabled={check.isPending || run.isPending} onClick={() => check.mutate()}>
              {check.isPending ? 'Checking…' : 'Check only'}
            </Button>
          )}
          <Button type="submit" disabled={!file || run.isPending}>
            <Upload aria-hidden /> {run.isPending ? 'Checking…' : 'Upload and check'}
          </Button>
        </form>
      )}
      {run.isError && (
        <p role="alert" className="mt-3 text-sm text-destructive">
          {run.error.message}
        </p>
      )}
      {check.isError && (
        <p role="alert" className="mt-3 text-sm text-destructive">
          {check.error.message}
        </p>
      )}
    </Card>
  )
}

function Report({ report, checkOnly }: { report: ImportValidationReport; checkOnly: boolean }) {
  return (
    <section
      aria-labelledby="report-h"
      className={cn(
        'rounded-card border bg-card shadow-card',
        report.valid ? 'border-success/30' : 'border-destructive/30',
      )}
    >
      <h2
        id="report-h"
        className={cn(
          'flex items-center gap-2 rounded-t-card border-b px-5 py-3 text-[15px] font-semibold',
          report.valid ? 'border-success/20 bg-success-soft text-success' : 'border-destructive/20 bg-danger-soft text-destructive',
        )}
      >
        {report.valid ? <CircleCheck aria-hidden className="size-5" /> : <CircleAlert aria-hidden className="size-5" />}
        {report.valid
          ? checkOnly
            ? 'The file is good. Nothing was saved: upload it to make a snapshot.'
            : 'The file is good. A new snapshot is ready to switch on.'
          : `${report.errors} ${report.errors === 1 ? 'mistake' : 'mistakes'} to fix. Nothing was saved.`}
      </h2>
      <div className="space-y-3 p-5">
        {Object.keys(report.counts ?? {}).length > 0 && (
          <p className="text-[13px] text-muted-foreground">
            {KINDS.map(([k, label]) => `${report.counts?.[k] ?? 0} ${label.toLowerCase()}`).join(' · ')}
          </p>
        )}
        {report.issues.length > 0 && (
          <ul className="divide-y divide-border rounded-lg border border-border">
            {report.issues.map((issue, i) => (
              <li key={i} className="flex items-start gap-3 px-4 py-2.5 text-[13px]">
                {issue.severity === 'ERROR' ? (
                  <CircleAlert aria-label="Mistake" className="mt-0.5 size-4 shrink-0 text-destructive" />
                ) : (
                  <TriangleAlert aria-label="Warning" className="mt-0.5 size-4 shrink-0 text-warning" />
                )}
                <span className="flex-1">
                  <span className="font-medium">{PROBLEM[issue.code] ?? issue.code}</span>
                  <span className="ml-2 font-mono text-xs text-muted-foreground">
                    {issue.path}
                    {issue.entity_id ? ` · ${issue.entity_id}` : ''}
                  </span>
                  <span className="block text-muted-foreground">{issue.message}</span>
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  )
}

function Snapshots({ orgId, canActivate }: { orgId: string; canActivate: boolean }) {
  const queryClient = useQueryClient()
  const key = qk.v2.snapshots(orgId)
  const list = useQuery({ queryKey: key, queryFn: ({ signal }) => listSnapshots(orgId, { signal }), retry: false })
  const activate = useMutation({
    mutationFn: (uuid: string) => activateSnapshot(orgId, uuid),
    onSettled: () => void queryClient.invalidateQueries({ queryKey: key }),
  })
  // After edits on the Network page: a new snapshot from the current records (PLT-02 compile).
  const build = useMutation({
    mutationFn: () => compileSnapshot(orgId),
    onSettled: () => void queryClient.invalidateQueries({ queryKey: key }),
  })
  return (
    <Card
      title="Snapshots"
      subtitle="The version of the network that checks and analyses run on. One is in use at a time."
    >
      <div>
        {canActivate && !isPractice() && (
          <div className="mb-3 flex justify-end">
            <Button size="sm" variant="outline" disabled={build.isPending} onClick={() => build.mutate()}>
              <Hammer aria-hidden /> {build.isPending ? 'Building…' : 'Build from current network'}
            </Button>
          </div>
        )}
        {list.isPending && <LoadingState label="Loading…" />}
        {list.isError && <ErrorState title="Could not load" message={list.error.message} onRetry={() => void list.refetch()} />}
        {list.data && list.data.length === 0 && (
          <p className="text-muted-foreground">No snapshot yet. Import a good file to make the first one.</p>
        )}
        {list.data && list.data.length > 0 && (
          <ul className="divide-y divide-border rounded-lg border border-border">
            {list.data.map((s) => (
              <li
                key={s.snapshot_uuid}
                className={cn('flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 text-[13px]', s.active && 'bg-primary-soft/60')}
              >
                <span className="flex items-center gap-2.5">
                  <span aria-hidden className={cn('size-2 rounded-full', s.active ? 'bg-success-fill' : 'bg-border-strong')} />
                  <span>
                    <span className="font-medium">
                      {s.snapshot_id} · version {s.revision}
                    </span>
                    <span className="ml-2 text-muted-foreground">{new Date(s.created_at).toLocaleString()}</span>
                  </span>
                </span>
                {s.active ? (
                  <span className="rounded-full border border-primary-border bg-primary-soft px-2 py-0.5 text-[12px] font-medium text-primary">
                    In use
                  </span>
                ) : (
                  canActivate && (
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={activate.isPending}
                      onClick={() => activate.mutate(s.snapshot_uuid)}
                    >
                      Switch on
                    </Button>
                  )
                )}
              </li>
            ))}
          </ul>
        )}
        {build.isError && (
          <p role="alert" className="mt-3 text-sm text-destructive">
            Not built: {build.error.message}
          </p>
        )}
        {build.isSuccess && (
          <p className="mt-3 text-sm text-muted-foreground">
            Built. Switch it on to use it for new checks.
          </p>
        )}
        {activate.isError && (
          <p role="alert" className="mt-3 text-sm text-destructive">
            Not switched on: {activate.error.message}
          </p>
        )}
      </div>
    </Card>
  )
}
