# ADR 0012 — Frontend layers, design system and map provider (UI redesign)

- Status: Proposed (D-96, D-97) — Aya 1 (UI owner) and Aya 2 to sign off
- Date: 2026-12-12
- Related: [frontend-architecture](../architecture/frontend-architecture.md),
  [design system](../design/design-system.md), [map architecture](../design/map-architecture.md), D-95

## Context

The V2 product needed one coherent visual language (Horizon reference: light canvas, green
primary, compact type, a real map) and a frontend structure that keeps four people from
stepping on each other. Sites had no coordinates (fixed by the proposed D-95).

## Decision

1. **Layers** `ui ← widgets ← features ← app`, enforced by ESLint `no-restricted-imports`.
   `features/` keeps its ownership folders (no full FSD rename). (D-96)
2. **Design tokens** in `tokens.css` (Horizon green, #0B7D3B), Inter Variable; legacy token
   names kept for the graph modules; contrast pairs tested. (D-96)
3. **Query keys** from `api/queryKeys.ts`, tenant-scoped `['v2', resource, orgId, …]`. (D-96)
4. **No Storybook**; a dev-only gallery route instead. (D-96)
5. **Map**: MapLibre GL JS (BSD-3-Clause) lazily loaded; OpenFreeMap tiles (free, no key, MIT
   project, OpenStreetMap data, attribution shown, no SLA); style URL configurable
   (`VITE_TRACE_MAP_STYLE_URL`); schematic fallback; trucks at home site, never as GPS. (D-97)

## Alternatives rejected

- Mapbox / Google Maps / MapTiler: API keys, billing accounts or paid tiers (CLAUDE.md §5 spirit:
  no paid services).
- Leaflet + raster OSM tiles: the OSM tile servers' usage policy forbids heavy app use; no
  vector recolouring.
- Full Feature-Sliced Design: moving owner folders would break every open branch for little gain.
- Storybook: second build and dependency tree disproportionate to team size and timeline.

## Consequences

- One external runtime dependency (tile host) for the background map only; the product works
  without it (schematic + list). Production should self-host or pin another host.
- New pages must use `Page`/`PageHeader`, tokens and the catalogue; lint blocks layer leaks.
