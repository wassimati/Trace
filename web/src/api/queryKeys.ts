/**
 * TanStack Query keys, in one place. Every organization-scoped key starts with
 * ['v2', <resource>, orgId], so the cache is tenant-scoped: data of one organization is never
 * served for another, `qk.v2.all` clears everything on sign-out, and invalidating
 * `qk.v2.<resource>(orgId)` refreshes that resource for that organization only.
 * The arrays are unchanged from before this module existed (no cache behaviour change).
 */
import type { NetworkEntity } from '@/api/types'

/** Ids may be null or undefined while a query is disabled (enabled: false); the key keeps that value. */
type Id = string | null | undefined

const v2 = {
  all: ['v2'] as const,
  snapshots: (orgId: Id) => ['v2', 'snapshots', orgId] as const,
  network: (orgId: Id) => ['v2', 'network', orgId] as const,
  networkEntity: (orgId: Id, entity: NetworkEntity) => ['v2', 'network', orgId, entity] as const,
  incidents: (orgId: Id) => ['v2', 'incidents', orgId] as const,
  decisions: (orgId: Id) => ['v2', 'decisions', orgId] as const,
  members: (orgId: Id) => ['v2', 'members', orgId] as const,
  vulnerabilities: (orgId: Id) => ['v2', 'vulnerabilities', orgId] as const,
  safetyEnvelope: (orgId: Id) => ['v2', 'safety-envelope', orgId] as const,
  integrations: (orgId: Id) => ['v2', 'integrations', orgId] as const,
  fuel: (orgId: Id, country: Id) => ['v2', 'fuel', orgId, country] as const,
  analysis: (orgId: Id, analysisId: Id) => ['v2', 'analysis', orgId, analysisId] as const,
  robustness: (orgId: Id, robustId: Id) => ['v2', 'robustness', orgId, robustId] as const,
  whyNot: (orgId: Id, analysisId: Id, planId: Id) => ['v2', 'why-not', orgId, analysisId, planId] as const,
  attribution: (orgId: Id, analysisId: Id, planId: Id) => ['v2', 'attribution', orgId, analysisId, planId] as const,
  scenario: (orgId: Id, analysisId: Id, scenarioId: Id) => ['v2', 'scenario', orgId, analysisId, scenarioId] as const,
}

/** Public demo / v1 keys (no organization) are not tenant data and stay next to their pages. */
export const qk = { v2 }
