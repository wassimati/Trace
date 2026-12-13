import { useMemo, useState } from 'react'
import type { ScenarioDetail } from '@/features/graph/types'
import { eventLabel } from '@/features/inspector/inspect'
import { sortEvents } from '@/features/timeline/derive'
import { formatMinutes } from '@/features/timeline/time'
import { useWorkspace } from '@/state/workspace'
import { cn } from '@/ui/utils'

/** QA-02: every evidence event of the active scenario, linkable by id. */
export function EvidenceTable({ scenario }: { scenario: ScenarioDetail | null }) {
  const selectedNodeId = useWorkspace((s) => s.selectedNodeId)
  const focusedEventId = useWorkspace((s) => s.focusedEventId)
  const focusEvent = useWorkspace((s) => s.focusEvent)
  const selectNode = useWorkspace((s) => s.selectNode)
  const [onlySelected, setOnlySelected] = useState(false)

  const rows = useMemo(() => {
    const all = sortEvents(scenario?.result.events ?? [])
    return onlySelected && selectedNodeId ? all.filter((e) => e.entity_id === selectedNodeId) : all
  }, [scenario, onlySelected, selectedNodeId])

  if (!scenario) return null

  return (
    <section aria-label="Evidence" className="rounded-card border border-border bg-card shadow-card">
      <div className="flex items-center justify-between border-b px-4 py-2">
        <h2 className="text-sm font-semibold">Evidence ({rows.length})</h2>
        <label className="flex items-center gap-2 text-xs">
          <input
            type="checkbox"
            checked={onlySelected}
            disabled={!selectedNodeId}
            onChange={(e) => setOnlySelected(e.target.checked)}
            className="size-4 accent-[var(--trace-primary)]"
          />
          Only {selectedNodeId ?? 'selected node'}
        </label>
      </div>
      <div className="max-h-72 overflow-auto">
        <table className="w-full border-collapse text-left text-sm">
          <thead className="sticky top-0 bg-card text-xs text-muted-foreground">
            <tr className="border-b">
              <th className="px-4 py-2 font-medium">Id</th>
              <th className="px-2 py-2 font-medium">Time</th>
              <th className="px-2 py-2 font-medium">Event</th>
              <th className="px-2 py-2 font-medium">Entity</th>
              <th className="px-2 py-2 font-medium">Caused by</th>
              <th className="px-2 py-2 font-medium">Detail</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((e) => (
              <tr
                key={e.id}
                className={cn('border-b last:border-0', e.id === focusedEventId && 'bg-primary-soft')}
                aria-current={e.id === focusedEventId ? 'true' : undefined}
              >
                <td className="px-4 py-1.5 font-mono text-xs">{e.id}</td>
                <td className="px-2 py-1.5 font-mono text-xs">{formatMinutes(e.t)}</td>
                <td className="px-2 py-1.5">{eventLabel(e.type)}</td>
                <td className="px-2 py-1.5">
                  <button type="button" className="font-mono underline-offset-2 hover:underline" onClick={() => selectNode(e.entity_id)}>
                    {e.entity_id}
                  </button>
                </td>
                <td className="px-2 py-1.5">
                  {e.cause_event_id ? (
                    <button
                      type="button"
                      className="font-mono text-xs text-info underline-offset-2 hover:underline"
                      onClick={() => focusEvent(e.cause_event_id ?? null)}
                    >
                      {e.cause_event_id}
                    </button>
                  ) : (
                    <span className="text-muted-foreground">—</span>
                  )}
                </td>
                <td className="px-2 py-1.5 font-mono text-xs text-muted-foreground">
                  {Object.entries(e.detail ?? {})
                    .map(([k, v]) => `${k}=${String(v)}`)
                    .join(' ')}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
