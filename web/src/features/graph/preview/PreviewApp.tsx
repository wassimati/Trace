import scenarioCompound from '@/mocks/fixtures/scenario_detail_compound.json'
import worldGraph from '@/mocks/fixtures/world_graph.json'
import { useWorkspace } from '@/state/workspace'
import { AnalysisWorkspace } from '../AnalysisWorkspace'
import type { ScenarioDetail, WorldGraph } from '../types'

// JSON imports widen literal unions (e.g. event type) to string; the fixtures are generated
// from the backend contract examples, so the cast is safe.
const graph = worldGraph as unknown as WorldGraph
const scenarios = [scenarioCompound as unknown as ScenarioDetail]

/** Stand-in for Aya 1's Scenario Lab: only selects the active scenario id. */
export function PreviewApp() {
  const active = useWorkspace((s) => s.activeScenarioId)
  const selectScenario = useWorkspace((s) => s.selectScenario)
  return (
    <div className="min-h-screen">
      <div role="status" className="bg-warning-soft px-6 py-2 text-center text-sm text-warning">
        PREVIEW — labelled FIXTURE data from the playbook, not engine results.
      </div>
      <main className="mx-auto max-w-[1400px] space-y-4 px-6 py-6">
        <h1 className="text-xl font-semibold">Graph workspace preview</h1>
        <div role="group" aria-label="Scenario" className="flex gap-2 text-sm">
          <button
            type="button"
            aria-pressed={active === null}
            className="rounded border px-3 py-1 aria-pressed:bg-primary aria-pressed:text-primary-foreground"
            onClick={() => selectScenario(null)}
          >
            Base world
          </button>
          {scenarios.map((s) => (
            <button
              key={s.summary.scenario_id}
              type="button"
              aria-pressed={active === s.summary.scenario_id}
              className="rounded border px-3 py-1 aria-pressed:bg-primary aria-pressed:text-primary-foreground"
              onClick={() => selectScenario(s.summary.scenario_id)}
            >
              {s.summary.label}
            </button>
          ))}
        </div>
        <AnalysisWorkspace graph={graph} scenarios={scenarios} />
      </main>
    </div>
  )
}
