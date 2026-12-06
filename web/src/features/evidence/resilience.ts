/**
 * Pure helpers for the resilience views (RES-05, Aya 2). Numbers are shown only when the
 * report's origin is ENGINE; anything else is labelled and its figures are withheld.
 */
import type { components } from '@/api/generated/openapi'

type S = components['schemas']
export type VulnerabilityReport = S['VulnerabilityReport']
export type Vulnerability = S['Vulnerability']
export type RobustnessReport = S['RobustnessReport']
export type Money = S['Money']

export const eur = (m: Money) =>
  new Intl.NumberFormat('en-IE', { style: 'currency', currency: m.currency ?? 'EUR', maximumFractionDigits: 0 }).format(
    m.amount_minor / 100,
  )

/** Only engine output may be shown as figures (CLAUDE.md honesty rules). */
export const showsNumbers = (r: { provenance: { origin: string } }) => r.provenance.origin === 'ENGINE'

export const FAILURE_LABEL: Record<Vulnerability['failure'], string> = {
  VEHICLE: 'Truck',
  DRIVER: 'Driver',
  TRANSFER: 'Transfer',
  SITE: 'Site',
}

/** Bar widths (0..1) relative to the largest cost without recovery in the report. */
export function barScale(failures: readonly Vulnerability[]): (m: Money) => number {
  const max = Math.max(0, ...failures.map((f) => f.cost_without_recovery.amount_minor))
  return (m) => (max > 0 ? Math.max(0, Math.min(1, m.amount_minor / max)) : 0)
}

/** What the recovery saved, in minor units (never negative: a plan only counts if it helps). */
export const saved = (v: Vulnerability) =>
  Math.max(0, v.cost_without_recovery.amount_minor - v.cost_after_recovery.amount_minor)

/** The row with the lowest cost at every grid value, per column (ties: first row). */
export function columnBest(report: RobustnessReport): number[] {
  return report.grid_values.map((_, col) => {
    let best = 0
    report.rows.forEach((r, i) => {
      if ((r.costs[col]?.amount_minor ?? Infinity) < (report.rows[best]?.costs[col]?.amount_minor ?? Infinity)) best = i
    })
    return best
  })
}

export const PARAMETER_LABEL: Record<string, string> = {
  repair_min: 'Repair time',
  unavailable_min: 'Driver away',
  delay_min: 'Delay',
  closed_min: 'Site closed',
}

/** Plan ids are `P-<SOURCE>-<signature>`; show the source in words and a short signature. */
export function planLabel(id: string): string {
  const [, source = '', ...rest] = id.split('-')
  const sig = rest.join('-').slice(0, 8)
  if (source === 'NO_ACTION') return 'Do nothing'
  if (source === 'GREEDY') return `Quick fix ${sig}`.trim()
  return `Plan ${sig || id}`
}
