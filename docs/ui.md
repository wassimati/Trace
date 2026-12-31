# UI and design system

Owners: Aya 1 (shell, design system, product screens), Aya 2 (graph, timeline, inspector,
evidence). This document fixes the shared foundation; layout details and visual craft
remain the UI owners' decisions.

Target feel: a mature, calm operations-intelligence product — Airbnb's simplicity, Linear's
precision, graph-tool functionality. Not a generic AI dashboard.

## Tokens — Sage & Graphite (light)

Defined in `web/src/styles/tokens.css`; exposed to Tailwind v4 via `@theme inline` in
`web/src/styles/index.css`.

| Token | Hex | Tailwind | Meaning |
|---|---|---|---|
| `--trace-background` | `#F4F3EF` | `bg-background` | Canvas (light stone) |
| `--trace-surface` | `#FFFFFF` | `bg-card` | Panels / cards |
| `--trace-primary` | `#356859` | `bg-primary`, `text-primary` | Single accent (sage) |
| `--trace-primary-soft` | `#E7F0EB` | `bg-primary-soft` | Accent background |
| `--trace-text` | `#202824` | `text-foreground` | Ink |
| `--trace-text-muted` | `#626C66` | `text-muted-foreground` | Secondary text |
| `--trace-border` | `#E2E7E3` | `border-border` | Thin borders |
| `--trace-danger` / `-soft` | `#B42318` / `#FEECE9` | `text-danger`, `bg-danger-soft` | Disrupted: root failure, hard violation |
| `--trace-warning` / `-soft` | `#9A5B16` / `#FFF3DF` | `text-warning`, `bg-warning-soft` | At risk: simulated lateness |
| `--trace-success` / `-soft` | `#26734D` / `#E8F3EC` | `text-success`, `bg-success-soft` | Recovered in selected scenario |
| `--trace-info` | `#365D88` | `text-info` | Analysis / context |
| `--trace-neutral` | `#636A75` | `text-neutral-status` | Unaffected; cancelled (dashed) |
| `--trace-graphite` | `#2B2F2E` | `text-graphite`, `bg-graphite` | Strong ink, illustration ground |
| `--trace-sage-light` | `#B9D3C7` | `bg-sage-light` | Active nav, done step, chart band (graphite text on it) |
| `--trace-amber` | `#D9912B` | `bg-amber` | At risk: **fill only** (2.6:1 on white); amber text uses `text-warning` |
| `--trace-incident` / `-soft` | `#C2493D` / `#FEF5F3` | `text-incident`, `bg-incident-soft` | The incident itself; text only on white (4.4:1 on stone) |

UI rebuild (2026-12): cards are `rounded-card` (1rem) with `shadow-card`, on the stone canvas.

Added in the design pass ("logistics control room"): `--trace-border-strong` (card outlines),
`--trace-panel-header` (header bands), `--trace-graphite` / `-raised` with `--trace-on-graphite`
/ `-muted` (app header, illustration ground), and the story aliases `--trace-disruption` (amber =
warning) and `--trace-recovery` (sage = primary) with `-line` variants for strokes on graphite.
Red (`--trace-danger`) stays for hard violations only. Contrast of every text pair is checked by
`web/src/styles/contrast.test.ts` (AA 4.5:1; 3:1 for graphics).

shadcn variables (`--background`, `--primary`, `--ring`, …) are mapped onto these tokens,
so shadcn components inherit the theme. Light theme only in P0.

## Typography, spacing, shape, motion

- IBM Plex Sans (system fallback); 14–16px body, 20–26px headings; big mono numbers for key costs.
- IBM Plex Mono (`font-mono`) for IDs and times (`L-12`, `11:35`).
- Spacing scale 4 / 8 / 12 / 16 / 24 / 32 px. Radius 6–8px (`--radius: 0.5rem`).
- Thin borders, restrained or no shadows, Lucide icons.
- Motion only for real changes (time scrub, overlay switch, stage status). Reduced
  motion is respected globally in `tokens.css`. One exception: the Overview's small
  chain-reaction illustration loops; with reduced motion it shows its final state.

**Avoid:** neon or purple gradients, decorative AI sparkles, heavy glassmorphism,
oversized rounded cards everywhere, excessive pills, animated backgrounds.

## shadcn/ui

`web/components.json` aliases: components `@/ui`, primitives `@/ui/primitives`, utils
`@/ui/utils`. Add components with:

```bash
cd web && npx shadcn@4.24.0 add <component>
```

`cn()` comes from the `cn` package (shadcn's current default), re-exported by
`@/ui/utils`. A `Button` primitive is already installed as a working example.

## Workspace layout (concept)

| Region | Content | Owner |
|---|---|---|
| Left — Trace | Real run events, tool outcomes, validation feedback, degraded states | Aya 1 |
| Centre — Network | Dependency graph: root incident, affected legs, transfer links | Aya 2 |
| Right — Inspector | Deadline, causal hops, evidence ids, selected scenario | Aya 2 |
| Bottom — Scenario Lab | Baseline / greedy / search / AI plans; cost and hard constraints | Aya 1 |
| Proof card | Actions, evidence, constraints, delta, assumptions | Aya 1 |

## User journey

1. **Overview** — healthy network, current world, incident composer.
2. **Incident intake** — structured form or free text; clarification if ambiguous.
3. **Impact workspace** — run trace + dependency graph + temporal replay.
4. **Scenario Lab** — feasible vs infeasible candidates with exact reasons.
5. **Proof card** — recommended plan with evidence and remaining assumptions.

A judge should understand the value in 30 seconds and reach the decision in one workspace.

## Interaction contract

- Selecting a scenario updates graph overlay and metrics from the **same `scenario_id`**
  (shared workspace state, `web/src/state/workspace.ts`).
- Selecting a node shows its causal path in the inspector.
- Scrubbing time derives visible status from simulated events (simulation minutes).
- P0 decision is read-only; P1 approval would change only the session sandbox.

## States every screen must handle

Loading · empty · ambiguous input (clarification) · provider unavailable (`LLM_DEGRADED`)
· no goal-achieving plan · failed run · completed.

## Honesty rules

- Display actual engine results only. Never show a fake progress step.
- Mock mode (`VITE_TRACE_DATA_MODE=mock`) shows a visible MOCK banner and is excluded
  from the submitted demo. Results with `origin` ≠ `ENGINE` are labelled.
- Colour is never the only status signal: pair it with text, icon or line style.
- Never label a plan "optimal"; say "best evaluated feasible plan".
