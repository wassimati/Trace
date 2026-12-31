/**
 * Role presets for the members screen (TEN-03). A preset only fills in permissions: the API
 * stores and checks permissions, never role names, so no contract change is involved.
 * The permission set mirrors backend/app/domain/v2/tenancy.py PERMISSIONS (closed set).
 */

export const PERMISSIONS = [
  { id: 'org:read', label: 'See the organization' },
  { id: 'org:admin', label: 'Manage the organization' },
  { id: 'member:admin', label: 'Manage members' },
  { id: 'network:read', label: 'See the network' },
  { id: 'network:write', label: 'Edit the network' },
  { id: 'import:run', label: 'Import data' },
  { id: 'snapshot:read', label: 'See snapshots' },
  { id: 'snapshot:activate', label: 'Activate a snapshot' },
  { id: 'incident:report', label: 'Report a breakdown' },
  { id: 'analysis:run', label: 'Run an analysis' },
  { id: 'analysis:read', label: 'See analyses' },
  { id: 'decision:approve', label: 'Approve a plan' },
  { id: 'decision:read', label: 'See decisions' },
  { id: 'integration:admin', label: 'Manage integrations' },
  { id: 'audit:read', label: 'Read the audit log' },
] as const

export type Permission = (typeof PERMISSIONS)[number]['id']

const ALL = PERMISSIONS.map((p) => p.id)
export const VIEWER: readonly Permission[] = ['org:read', 'network:read', 'snapshot:read', 'analysis:read', 'decision:read']

export const ROLE_PRESETS: { name: string; description: string; permissions: readonly Permission[] }[] = [
  { name: 'Admin', description: 'Everything, including members and integrations.', permissions: ALL },
  {
    name: 'Planner',
    description: 'Keeps the network up to date, reports breakdowns and runs analyses.',
    permissions: [...VIEWER, 'network:write', 'import:run', 'snapshot:activate', 'incident:report', 'analysis:run'],
  },
  {
    name: 'Approver',
    description: 'Reviews analyses and approves the plan to carry out.',
    permissions: [...VIEWER, 'incident:report', 'decision:approve', 'audit:read'],
  },
  { name: 'Viewer', description: 'Can look at everything, change nothing.', permissions: VIEWER },
]

/** The preset whose permissions are exactly these, or "Custom". */
export function roleName(permissions: readonly string[]): string {
  const have = new Set(permissions)
  const match = ROLE_PRESETS.find((r) => r.permissions.length === have.size && r.permissions.every((p) => have.has(p)))
  return match?.name ?? 'Custom'
}

export function permissionLabel(id: string): string {
  return PERMISSIONS.find((p) => p.id === id)?.label ?? id
}
