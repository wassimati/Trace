/**
 * Workspace state shared by graph, timeline, inspector, evidence and Scenario Lab.
 * Owner: Aya 2 (VIS-02). Shape to be confirmed with Aya 1 before FE-05 consumes it.
 *
 * One active scenario id drives every panel, so all of them always show the same result.
 * `timeCursor` is SIMULATION time in minutes; `null` means "end of day" (final outcomes).
 */
import { create } from 'zustand'

export interface WorkspaceState {
  /** Scenario shown by graph overlay, timeline, inspector and metrics. null = base world. */
  activeScenarioId: string | null
  /** Graph node (vehicle, leg, shipment, incident) whose details the inspector shows. */
  selectedNodeId: string | null
  /** Simulation minute for replay; null = show final scenario state. */
  timeCursor: number | null
  /** Evidence event highlighted in timeline / evidence table (e.g. "ev-15"). */
  focusedEventId: string | null
  /** Graph filter: only nodes affected in the active scenario (plus direct context). */
  affectedOnly: boolean

  selectScenario: (scenarioId: string | null) => void
  selectNode: (nodeId: string | null) => void
  setTimeCursor: (t: number | null) => void
  focusEvent: (eventId: string | null) => void
  setAffectedOnly: (value: boolean) => void
  reset: () => void
}

const initial = {
  activeScenarioId: null,
  selectedNodeId: null,
  timeCursor: null,
  focusedEventId: null,
  affectedOnly: false,
} satisfies Partial<WorkspaceState>

export const useWorkspace = create<WorkspaceState>()((set) => ({
  ...initial,
  // Switching scenario keeps the selected node (compare the same entity across futures) but
  // clears replay and evidence focus, which belong to the previous scenario's events.
  selectScenario: (scenarioId) =>
    set((s) =>
      s.activeScenarioId === scenarioId
        ? s
        : { activeScenarioId: scenarioId, timeCursor: null, focusedEventId: null },
    ),
  selectNode: (nodeId) => set({ selectedNodeId: nodeId }),
  setTimeCursor: (t) => set({ timeCursor: t === null ? null : Math.max(0, Math.round(t)) }),
  focusEvent: (eventId) => set({ focusedEventId: eventId }),
  setAffectedOnly: (value) => set({ affectedOnly: value }),
  reset: () => set(initial),
}))
