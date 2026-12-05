/**
 * Reading a benchmark report (GET /api/benchmarks/latest) for the honest AI page (TEN-09).
 * Every number here is taken from the report as the engine wrote it; this file only picks,
 * counts and labels. Nothing is estimated, rounded into a claim or filled in.
 */
import type { BenchmarkReport } from '@/api/types'

/** The approaches a report may hold, in the order the page shows them. */
export const APPROACHES = [
  { key: 'no_action', label: 'Do nothing' },
  { key: 'greedy', label: 'Quick-fix rule' },
  { key: 'search', label: "TRACE's search" },
  { key: 'search_expanded', label: 'Bigger search' },
  { key: 'llm', label: "The AI's best idea" },
] as const

export type ApproachKey = (typeof APPROACHES)[number]['key']

/** One approach on one case: its cost, or no feasible plan, or not run. */
export type Cell = { kind: 'cost'; eur: number } | { kind: 'none' } | { kind: 'missing' }

export interface CaseRow {
  id: string
  label: string
  /** A case kept out while the approaches were tuned ("held out"). */
  heldOut: boolean
  cells: Record<ApproachKey, Cell>
  /** The cheapest cost on this row, if any approach found a plan. */
  best: number | null
}

export function cellOf(value: Record<string, unknown> | undefined): Cell {
  if (!value) return { kind: 'missing' }
  const eur = value.objective_eur
  if (typeof eur === 'number' && value.feasible !== false) return { kind: 'cost', eur }
  return { kind: 'none' }
}

/** "heldout_slow_transfer" -> "Slow transfer"; "demo" -> "The demo breakdown". */
export function caseLabel(id: string): string {
  if (id === 'demo') return 'The demo breakdown'
  const words = id.replace(/^heldout_/, '').replace(/_/g, ' ')
  return words.charAt(0).toUpperCase() + words.slice(1)
}

export function caseRows(report: BenchmarkReport): CaseRow[] {
  return Object.entries(report.cases).map(([id, byApproach]) => {
    const cells = Object.fromEntries(
      APPROACHES.map((a) => [a.key, cellOf(byApproach[a.key] as Record<string, unknown> | undefined)]),
    ) as Record<ApproachKey, Cell>
    const costs = Object.values(cells).flatMap((c) => (c.kind === 'cost' ? [c.eur] : []))
    return { id, label: caseLabel(id), heldOut: id.startsWith('heldout_'), cells, best: costs.length ? Math.min(...costs) : null }
  })
}

export interface Comparison {
  cases: number
  /** Cases where both approaches found a plan. */
  compared: number
  cheaper: number
  same: number
  dearer: number
}

/** How `a` compares with `b` on cost, case by case (only where both found a plan). */
export function compare(rows: readonly CaseRow[], a: ApproachKey, b: ApproachKey): Comparison {
  const out: Comparison = { cases: rows.length, compared: 0, cheaper: 0, same: 0, dearer: 0 }
  for (const row of rows) {
    const x = row.cells[a]
    const y = row.cells[b]
    if (x.kind !== 'cost' || y.kind !== 'cost') continue
    out.compared += 1
    if (x.eur < y.eur) out.cheaper += 1
    else if (x.eur === y.eur) out.same += 1
    else out.dearer += 1
  }
  return out
}

/** True when the report has AI results at all (HYBRID runs only). */
export const hasAi = (rows: readonly CaseRow[]) => rows.some((r) => r.cells.llm.kind !== 'missing')

export interface IntakeSummary {
  total: number
  correct: number
}

/** Free-text reports: how many the intake handled as expected (asked when it should, and only then). */
export function intakeSummary(report: BenchmarkReport): IntakeSummary {
  const cases = Object.values(report.intake)
  return { total: cases.length, correct: cases.filter((c) => c.ok === true).length }
}

/** One honest sentence, counted from the table: how often the AI's best idea beat the search. */
export function aiSentence(c: Comparison): string {
  const missing = c.cases - c.compared
  const parts = [
    `Of the ${c.compared} test cases where both found a plan, the AI's best idea was cheaper than TRACE's search in ${c.cheaper}, as cheap in ${c.same} and more expensive in ${c.dearer}.`,
    c.cheaper === 0 && c.compared > 0 ? 'The AI never beat the search: its value is extra ideas, all checked, not better answers.' : '',
    missing > 0 ? `In the other ${missing === 1 ? 'case' : `${missing} cases`}, at least one of them found no workable plan.` : '',
  ]
  return parts.filter(Boolean).join(' ')
}
