# ui

Owner: **Aya 1** · Ticket(s): FE-01 · Status: **in review**

Shared UI. Status labels must never rely on colour alone.

| File | Exports |
|---|---|
| `primitives/button.tsx` | `Button` (shadcn) |
| `primitives/table.tsx` | `Table`, `TableHeader`, `TableBody`, `TableRow`, `TableHead`, `TableCell`, … (shadcn) |
| `status-label.tsx` | `StatusLabel` — `disrupted` · `at-risk` · `recovered` · `neutral` · `info`, icon + text |
| `states.tsx` | `LoadingState`, `EmptyState`, `ErrorState` (optional API `code` and `onRetry`) |
| `panel.tsx` | `Panel` — labelled workspace region |
| `page-header.tsx` | `PageHeader`: title + at most one sentence + actions |
| `info-tip.tsx` | `InfoTip`: the "i" button; the explanation opens on click or tap |
| `details.tsx` | `Details`: folded section, closed by default |
| `tabs.tsx` | `Tabs`, `TabsList`, `TabsTrigger`, `TabsContent` (Radix) |
| `stat.tsx` | `Stat`: a label and a number (engine, API or labelled fixture only) |
| `utils.ts` | `cn()` |

Add shadcn primitives with `npx shadcn@4.24.0 add <name>`. Fonts (Inter Variable, IBM Plex Mono)
are self-hosted via `@fontsource` and imported in `src/main.tsx`.

See `docs/team/` for the full work package and `docs/ui.md` for the design system.
