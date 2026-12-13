# Component catalogue

Live examples: dev-only gallery at `/dev/gallery` (`npm run dev`). All components live in
`web/src/ui` unless noted; none fetches data.

| Component | File | Use |
|---|---|---|
| `Page`, `PageHeader` | `ui/page-header.tsx` | Page frame (width, padding) and header: back link, title, lead, meta chips, actions |
| `Card` | `ui/card.tsx` | White bordered card with 15px title and optional action |
| `MetricStrip` | `ui/metric-strip.tsx` | Horizon KPI strip: one card, coloured accents, real figures only |
| `Kpi`, `Stat` | `ui/kpi.tsx`, `ui/stat.tsx` | Single figure with label and explanation |
| `StatusLabel` | `ui/status-label.tsx` | Icon + word status pill |
| `InfoTip`, `Details` | `ui/info-tip.tsx`, `ui/details.tsx` | Longer explanations behind a control |
| `TabsList`, `TabsTrigger`, `TabsContent` | `ui/tabs.tsx` | Accessible tabs (Radix) |
| `LoadingState`, `ErrorState`, `EmptyState` | `ui/states.tsx` | The three non-data states |
| `Skeleton`, `CardSkeleton` | `ui/skeleton.tsx` | Loading placeholders (decorative + status text) |
| `Button` (default, outline, secondary, ghost, link, destructive; sizes sm/default/lg/icon) | `ui/primitives/button.tsx` | Actions |
| `Table` primitives | `ui/primitives/table.tsx` | Data tables (sunken head, hover, selected rows, tabular cells) |
| `Label`, `RadioGroup`, `Textarea` | `ui/primitives/*` | Form primitives (shadcn/Radix); dialogs use `radix-ui` directly (mobile drawer) |
| `LazyGeoMap`, `MapLegend`, `MapControls`, `MarkerChip` | `ui/map/` | Map primitives (see map-architecture.md) |
| `OperationalMap` | `widgets/operational-map/` | TRACE map of sites and trucks with list view and schematic fallback |
| `SchematicMap` | `widgets/operational-map/SchematicMap.tsx` | Not-to-scale network drawing |
| `AppShell` | `app/AppShell.tsx` | Grouped sidebar, mobile drawer, top bar, demo banner |

Adding a component: put it in `ui/` only if it has no TRACE knowledge; otherwise `widgets/`
(shared by several pages) or the feature folder. Add it to the gallery and to this table.
