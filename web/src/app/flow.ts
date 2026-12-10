/**
 * The incident flow: four steps, one page each. Step 1 has no run yet; the others belong to
 * one run (/impact/:runId, /plans/:runId, /proof/:runId).
 */
export const FLOW = [
  { key: 'report', label: 'Report incident', path: '/report' },
  { key: 'impact', label: 'See the impact', path: '/impact' },
  { key: 'plans', label: 'Compare plans', path: '/plans' },
  { key: 'proof', label: 'Approve & proof', path: '/proof' },
] as const

export type FlowKey = (typeof FLOW)[number]['key']

/** URL of a step. Steps 2-4 need a run; without one they open their empty state. */
export function flowPath(key: FlowKey, runId?: string): string {
  const step = FLOW.find((s) => s.key === key)!
  if (key === 'report' || !runId) return step.path
  return `${step.path}/${encodeURIComponent(runId)}`
}

/** The step a pathname belongs to, or null outside the flow. */
export function flowStepOf(pathname: string): { key: FlowKey; runId?: string } | null {
  for (const step of FLOW) {
    if (pathname === step.path || pathname.startsWith(step.path + '/')) {
      const rest = pathname.slice(step.path.length + 1)
      return { key: step.key, runId: rest ? decodeURIComponent(rest.split('/')[0]!) : undefined }
    }
  }
  return null
}
