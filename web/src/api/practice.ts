/**
 * Practice mode for accounts and teams (TEN-01, TEN-03). Owner: Aya 1.
 *
 * Lets a visitor try sign-in, creating a team and adding members with sample data when the
 * real sign-in is not switched on. It is opt-in (the visitor clicks "Try it with sample data"),
 * always labelled on screen, kept only in this browser tab (sessionStorage) and never sent to
 * the server. Outside practice mode the v2 client talks to the real API only.
 */
import { ApiRequestError } from './client'
import sampleImports from '@/features/account/sampleImports.json'
import sampleNetwork from '@/features/account/sampleNetwork.json'
import type {
  ImportValidationReport,
  Me,
  MembershipUpsert,
  MembershipView,
  NetworkEntity,
  NetworkRecord,
  Organization,
  SnapshotSummary,
} from './types'

const KEY = 'trace.practice'

/** Fictional people and places from the demo world (Semicolon Logistics, North/South Hub). */
export const SAMPLE = {
  me: { user_id: '00000000-0000-4000-8000-00000000da0a', name: 'Dana Dispatcher', email: 'dana@semicolon.example' },
  password: 'practice-only',
  company: 'Semicolon Logistics',
  sites: ['HUB-N', 'HUB-S'],
  people: [
    { user_id: '00000000-0000-4000-8000-0000000000a1', name: 'Omar Approver', role: 'Approver', sites: [], limit: 500 },
    { user_id: '00000000-0000-4000-8000-0000000000a2', name: 'Sam Planner', role: 'Planner', sites: ['HUB-N'], limit: null },
    { user_id: '00000000-0000-4000-8000-0000000000a3', name: 'Lea Viewer', role: 'Viewer', sites: [], limit: null },
  ],
} as const

interface State {
  name: string
  orgs: Organization[]
  members: MembershipView[]
  /** org id -> its network records (a new practice team starts with the demo network) */
  network?: Record<string, NetworkRecord[]>
  /** org id -> snapshots made from the sample files */
  snapshots?: Record<string, SnapshotSummary[]>
}

const ENTITIES: NetworkEntity[] = ['sites', 'lanes', 'vehicles', 'drivers', 'legs', 'shipments']

/** Lanes have no id of their own: their record id is origin-destination. */
export function recordId(entity: NetworkEntity, data: Record<string, unknown>): string {
  return entity === 'lanes' ? `${String(data.origin)}-${String(data.destination)}` : String(data.id)
}

function demoNetwork(): NetworkRecord[] {
  const net = sampleNetwork as unknown as Record<NetworkEntity, Record<string, unknown>[]>
  return ENTITIES.flatMap((entity) =>
    net[entity].map((data) => ({ id: recordId(entity, data), entity, data, version: 1 })),
  )
}

function records(s: State, orgId: string): NetworkRecord[] {
  if (!s.orgs.some((o) => o.org_id === orgId)) throw new ApiRequestError(404, 'NOT_FOUND', 'organization not found')
  s.network ??= {}
  return (s.network[orgId] ??= demoNetwork())
}

function read(): State | null {
  try {
    const raw = sessionStorage.getItem(KEY)
    return raw ? (JSON.parse(raw) as State) : null
  } catch {
    return null
  }
}

function write(state: State): void {
  sessionStorage.setItem(KEY, JSON.stringify(state))
}

function state(): State {
  const s = read()
  if (!s) throw new ApiRequestError(401, 'UNAUTHORIZED', 'Practice mode has ended')
  return s
}

export function isPractice(): boolean {
  return read() !== null
}

export function startPractice(name: string): void {
  write({ name: name.trim() || SAMPLE.me.name, orgs: [], members: [] })
}

export function stopPractice(): void {
  sessionStorage.removeItem(KEY)
}

/** The sample person's name for a user ID (practice only; the real API shares no names). */
export function sampleName(userId: string): string | undefined {
  if (userId === SAMPLE.me.user_id) return read()?.name
  return SAMPLE.people.find((p) => p.user_id === userId)?.name
}

const ALL = [
  'org:read',
  'org:admin',
  'member:admin',
  'network:read',
  'network:write',
  'import:run',
  'snapshot:read',
  'snapshot:activate',
  'incident:report',
  'analysis:run',
  'analysis:read',
  'decision:approve',
  'decision:read',
  'integration:admin',
  'audit:read',
]

export const practiceApi = {
  me(): Me {
    const s = state()
    return {
      user_id: SAMPLE.me.user_id,
      display_name: s.name,
      memberships: s.members.filter((m) => m.user_id === SAMPLE.me.user_id),
    }
  },
  orgs(): Organization[] {
    return state().orgs
  },
  createOrg(name: string): Organization {
    const s = state()
    const org: Organization = {
      org_id: `00000000-0000-4000-9000-${String(s.orgs.length + 1).padStart(12, '0')}`,
      name,
      created_at: new Date().toISOString(),
    }
    s.orgs.unshift(org)
    s.members.push({
      membership_id: `practice-${org.org_id}-me`,
      org_id: org.org_id,
      user_id: SAMPLE.me.user_id,
      permissions: [...ALL],
      site_ids: null,
      approval_limit: null,
    })
    write(s)
    return org
  },
  members(orgId: string): MembershipView[] {
    const s = state()
    if (!s.orgs.some((o) => o.org_id === orgId)) throw new ApiRequestError(404, 'NOT_FOUND', 'organization not found')
    return s.members.filter((m) => m.org_id === orgId)
  },
  putMember(orgId: string, body: MembershipUpsert): MembershipView {
    const s = state()
    if (body.user_id === SAMPLE.me.user_id) throw new ApiRequestError(403, 'FORBIDDEN', 'you cannot change your own membership')
    if (!sampleName(body.user_id)) {
      throw new ApiRequestError(404, 'NOT_FOUND', 'In practice mode you can add Omar, Sam or Lea (sample people)')
    }
    const view: MembershipView = {
      membership_id: `practice-${orgId}-${body.user_id}`,
      org_id: orgId,
      user_id: body.user_id,
      permissions: [...body.permissions],
      site_ids: body.site_ids ?? null,
      approval_limit: body.approval_limit ?? null,
    }
    s.members = [...s.members.filter((m) => !(m.org_id === orgId && m.user_id === body.user_id)), view]
    write(s)
    return view
  },
  /** The real validator's saved report for a sample file; a valid one adds a snapshot. */
  sampleImport(orgId: string, which: 'demo_mini' | 'invalid'): ImportValidationReport {
    const s = state()
    records(s, orgId)
    const report = (sampleImports as unknown as Record<string, ImportValidationReport>)[which]!
    if (report.valid) {
      s.snapshots ??= {}
      const list = (s.snapshots[orgId] ??= [])
      if (!list.some((x) => x.content_hash === report.snapshot_hash)) {
        list.unshift({
          snapshot_uuid: `00000000-0000-4000-a000-${String(list.length + 1).padStart(12, '0')}`,
          snapshot_id: 'demo-mini',
          revision: list.length + 1,
          content_hash: report.snapshot_hash ?? '',
          active: false,
          created_at: new Date().toISOString(),
        })
      }
      write(s)
    }
    return report
  },
  listSnapshots(orgId: string): SnapshotSummary[] {
    const s = state()
    records(s, orgId)
    return s.snapshots?.[orgId] ?? []
  },
  activateSnapshot(orgId: string, uuid: string): SnapshotSummary {
    const s = state()
    const list = s.snapshots?.[orgId] ?? []
    const target = list.find((x) => x.snapshot_uuid === uuid)
    if (!target) throw new ApiRequestError(404, 'NOT_FOUND', 'snapshot not found')
    for (const x of list) x.active = x === target
    write(s)
    return target
  },
  logout(): void {
    stopPractice()
  },
  listNetwork(orgId: string, entity: NetworkEntity): NetworkRecord[] {
    const s = state()
    const out = records(s, orgId).filter((r) => r.entity === entity)
    write(s)
    return out.sort((a, b) => a.id.localeCompare(b.id))
  },
  createNetwork(orgId: string, entity: NetworkEntity, id: string, data: Record<string, unknown>): NetworkRecord {
    const s = state()
    const list = records(s, orgId)
    if (list.some((r) => r.entity === entity && r.id === id)) {
      throw new ApiRequestError(409, 'CONFLICT', `${entity} record ${id} already exists`)
    }
    const record: NetworkRecord = { id, entity, data, version: 1 }
    list.push(record)
    write(s)
    return record
  },
  replaceNetwork(orgId: string, entity: NetworkEntity, id: string, data: Record<string, unknown>, version: number): NetworkRecord {
    const s = state()
    const list = records(s, orgId)
    const i = list.findIndex((r) => r.entity === entity && r.id === id)
    const current = list[i]
    if (!current) throw new ApiRequestError(404, 'NOT_FOUND', `${entity} record ${id} not found`)
    if (current.version !== version) {
      throw new ApiRequestError(412, 'PRECONDITION_FAILED', 'This record changed since you opened it: reload and retry', {
        current_version: current.version,
      })
    }
    const record: NetworkRecord = { id, entity, data, version: version + 1 }
    list[i] = record
    write(s)
    return record
  },
  deleteNetwork(orgId: string, entity: NetworkEntity, id: string, version: number): void {
    const s = state()
    const list = records(s, orgId)
    const current = list.find((r) => r.entity === entity && r.id === id)
    if (!current) throw new ApiRequestError(404, 'NOT_FOUND', `${entity} record ${id} not found`)
    if (current.version !== version) throw new ApiRequestError(409, 'VERSION_MISMATCH', 'This record changed: reload and retry')
    s.network![orgId] = list.filter((r) => r !== current)
    write(s)
  },
}
