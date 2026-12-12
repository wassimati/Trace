# TRACE design system — "Horizon green"

Source of truth: `web/src/styles/tokens.css` (values) and `web/src/styles/index.css`
(`@theme inline` → Tailwind classes). Feature code never uses hex literals. Reference: the
Horizon Fleet dashboard (Dribbble shot 46240176): light canvas, white cards, one green accent,
compact type, a light map with chips.

## Colour

| Role | Token | Value | Tailwind |
|---|---|---|---|
| Primary (actions, active nav, recommended) | `--trace-primary` | `#0B7D3B` | `bg-primary`, `text-primary` |
| Primary hover / pressed | `--trace-primary-hover` / `-pressed` | `#09652F` / `#075427` | `hover:bg-primary-hover` |
| Primary soft / border | `--trace-primary-soft` / `-border` | `#E9F6ED` / `#C8E6D0` | `bg-primary-soft` |
| Canvas | `--trace-background` | `#F6F7F6` | `bg-background` |
| Card | `--trace-surface` | `#FFFFFF` | `bg-card` |
| Sunken surface (table head, chips) | `--trace-surface-2` | `#F8F9F8` | `bg-surface-2` |
| Border / strong | `--trace-border` / `-strong` | `#E8EBE8` / `#DCE2DD` | `border-border` |
| Text / muted / subtle | `--trace-text` / `-muted` / `-subtle` | `#202521` / `#656D68` / `#929A94` | `text-foreground`, `text-muted-foreground`, `text-subtle-foreground` (decorative only) |
| Success / warning / danger / info (text-safe) | `--trace-success` … | `#11703B` / `#8A5A00` / `#B42F2F` / `#23689F` | `text-success` … + `-soft` backgrounds |
| Fills (dots, bars, markers) | `--trace-success-fill`, `--trace-amber`, `--trace-danger-fill`, `--trace-info-fill`, `--trace-teal` | `#168447`, `#E5A117`, `#DC4545`, `#2877B7`, `#18B3A5` | `bg-success-fill` … |
| Charts | `--trace-chart-1/2/3`, `-warning`, `-critical`, `-neutral`, `-grid` | `#78B969`, `#18B3A5`, `#0B7D3B`, `#E5A117`, `#DC4545`, `#BBC5BE`, `#EEF1EE` | read via `getComputedStyle` in charts |
| Map | `--trace-map-land/park/water/road/road-major/label` | `#F3F4F2`, `#C9ECD2`, `#9FD8EE`, `#FFF`, `#E3E7E3`, `#6F7771` | basemap recolour |
| Graphite (hub pills) | `--trace-graphite` | `#202521` | `bg-graphite text-on-graphite` |

Rules: fills are never used for text; every text/background pair is in
`styles/contrast.test.ts` (WCAG 2.2 AA, ≥ 4.5:1 body, ≥ 3:1 large/UI). Colour never carries
meaning alone (icon, word or count repeats it). Legacy variable names (`--trace-recovery`,
`--trace-disruption`, …) are kept for the graph/timeline modules.

## Type

Inter Variable (`cv11`, `ss03`), IBM Plex Mono for ids and hashes. Base 14px / 1.45.

| Use | Size / weight |
|---|---|
| Page title (h1) | 22px semibold, tight tracking |
| Card title | 15px semibold |
| Body, table cells, inputs | 13–14px |
| Meta, notes, chips | 11–12px |
| Figures (KPI) | 22px mobile / 26px desktop semibold, `figure` utility (tabular numbers) |

## Shape, depth, spacing

Radius 8px (controls), 12px (`rounded-card`); shadow-card `0 1px 2px rgb(32 37 33 / .04)`
(near flat), shadow-overlay for popovers/markers. 4px spacing grid; cards pad 16/20px; page
gutter 16/24/32px; grid gap 20px. Layout: 12 columns on `xl` (analytics 5 + map 7 on the
Overview; work 8 + rail 4 on Decisions), stacking below.

## Motion

Functional only: drawer slide 200ms, overlay fade 160ms, map fit 500ms, hover colour 150ms.
`prefers-reduced-motion: reduce` turns animations off (global rule in `tokens.css`, map
animations use duration 0).

## Elevation of meaning

- One primary action per region (green). Secondary = outline. Tertiary = ghost/link.
- Status pills: `StatusLabel` (icon + word). Origin chips (`Your network records`, `Demo data
  (synthetic)`, `not an engine result`) are mandatory wherever figures appear.
