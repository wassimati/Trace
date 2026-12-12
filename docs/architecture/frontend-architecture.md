# Frontend architecture

Status: introduced by the UI redesign (branch `feat/v2-ui-redesign`), decision D-96 (proposed,
Aya 1 and Aya 2 to sign off). Stack unchanged: React 19, React Router 8, TanStack Query 5,
Tailwind 4, Radix, cva, lucide, recharts, @xyflow/react, zustand, Vitest, Playwright.

## Layers (pragmatic Feature-Sliced Design)

```mermaid
flowchart TB
  app["app/ — shell, router, route guards"] --> features
  features["features/&lt;area&gt;/ — pages and their parts (owner boundaries, CLAUDE.md §2)"] --> widgets
  widgets["widgets/ — composed TRACE blocks used by several pages (operational map)"] --> ui
  features --> ui
  ui["ui/ — design system: tokens use, primitives, layout, map primitives (no TRACE data)"]
  features --> api["api/ — client, v2 calls, generated types, queryKeys"]
  widgets --> apiTypes["api/types (types only)"]
  features --> state["state/ — session, workspace stores"]
```

Imports point **down only**. Enforced by `no-restricted-imports` in `web/eslint.config.js`:

| Layer | May not import |
|---|---|
| `ui/` | `app`, `features`, `widgets`, `api/*` (except `api/types`), `state/*` |
| `widgets/` | `app`, `features` |
| `features/` | `app` (one listed exception: `account/PracticeSignIn.tsx` reads the sign-in return key; to move into `state/`) |
| everything | `mocks` (only through `api/client`), `maplibre-gl` (only `ui/map/GeoMap.tsx`) |

We did not rename `features/` into FSD "pages/entities": the folders are the team's ownership
boundaries, and moving them would break every open branch. Full FSD would be disproportionate.

## Data access

- Every server call lives in `api/` (`client.ts` for v1/demo, `v2.ts` for organizations).
- **Query keys** are built by `api/queryKeys.ts` (`qk.v2.*`). Every organization key starts
  `['v2', resource, orgId, …]`: the cache is **tenant-scoped**, sign-out removes `qk.v2.all`,
  invalidation targets one resource of one organization. The arrays are identical to the
  previous inline ones (no behaviour change). Public demo keys stay next to their pages.
- Components never compute new operational metrics: they show API/engine figures, counts of
  records, or differences between two engine figures, with their origin label.

## Component library

`src/ui/` is the single design system (catalogue: `docs/design/component-catalog.md`). Instead
of Storybook there is a **dev-only gallery** at `/dev/gallery` (`src/app/dev/Gallery.tsx`,
registered only when `import.meta.env.DEV`, lazy, absent from production builds). Storybook
would add a second build and a large dependency tree for a 4-person, one-week project; D-96.

## Performance

- The map library is in its own lazy chunk (`React.lazy`).
- Route-level code splitting: see `docs/implementation/ui-redesign-progress.md` for status.
- Fonts: Inter Variable (one variable file) and IBM Plex Mono, self-hosted via fontsource.

## Testing

Vitest + Testing Library (jsdom) for components and pure models; Playwright e2e in `web/e2e`
(Aya 2); contrast pairs in `styles/contrast.test.ts`; screenshots at 1440/1280/1024/768/390.
