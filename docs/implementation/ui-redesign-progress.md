# UI redesign — baseline and progress

Branch `feat/v2-ui-redesign` (Wassim, with Claude Code). Not merged: needs the UI owners'
review (Aya 1: shell, design system, product screens; Aya 2: evidence/graph modules touched
presentationally) and green CI.

## Baseline (2026-12-12)

| Item | State |
|---|---|
| Base commit | `38f9ed5` = head of PR #51 (latest verified V2 candidate), tag `ui-redesign-baseline` |
| `develop` | `be1b5a2` (merge of #42); not modified by this work |
| `main` / public V1 deployment | untouched |
| PR #46, #48, #50, #51 | open, **no reviews** → not merged into `develop`; the redesign branches from #51's head, which contains them |
| PR #47 | closed as superseded: its code and results are byte-identical in #50 (verified by content comparison) |
| PR #14 (ENG-07 / FX-06 positioning) | kept open as **deferred** work ("oracle pending, do not merge") |

### FX decisions — whose decision, what is still open

| Item | Wassim's position (recorded 2026-12-12) | Team sign-off |
|---|---|---|
| FX-12 turnaround after deadhead | adopt OA-01 (no turnaround after a deadhead; €1,660 baseline) | ☐ Aya 1 ☐ Aya 2 ☐ Soultane |
| FX-06 L-14 carries no cargo | accept | ☐ Aya 1 ☐ Aya 2 ☐ Soultane |
| FX-13 outside obligation (ENG-07 scenario) | reject as a fixture assumption (not in the playbook); #14 stays deferred | ☐ Aya 1 ☐ Aya 2 ☐ Soultane |

The FX rows in `docs/decisions.md` are unchanged: they move to "adopted" only after sign-off.

## Phases

| Phase | Content | Status |
|---|---|---|
| A | Baseline, reference analysis, before screenshots (32) | done |
| B | Tokens, Inter, primitives, shell, query keys, layer lint, D-95 contract, map primitives | done |
| C | Overview (KPI strip, analytics + map 7/12), Network & fleet (map, counts, position fields), Decisions (ranked engine plans, sticky report rail) | done |
| D | Resilience, AI transparency, Data, Team & roles, Members, sign-in, driver confirmation, welcome, not found, demo overview, product tour, guided, incident, workspace | done |
| E | Route code splitting, dev gallery, overflow fixes, regression run, after screenshots, docs | done |

## Verification (2026-12-13, branch head)

| Check | Result |
|---|---|
| `make lint` (ruff, ruff format, eslint incl. layer rules, tsc) | pass |
| Vitest | 58 files, 430 tests pass |
| `npm run build` | pass; entry chunk 925 kB → 80 kB raw (26 kB gzip); map chunk lazy (303 kB gzip); dev gallery absent from `dist` |
| `make contracts-check` | pass (D-95 generated files in sync) |
| Backend unit suite | pass |
| PostgreSQL suites (platform, contracts, resilience; tenancy, identity, new D-95 test) | 365 + 80 pass, 0 skipped |
| Playwright e2e (dev project, installed Chrome) | 9/9 (one stale colour pin fixed: it already failed on the baseline) |
| Real-stack API journey (Keycloak → BFF → FastAPI → PostgreSQL → workers) | 57/57 |
| Browser checks on the real stack (`ui_completion`) | 18/18 |
| Hex colours in feature code | 0 |
| Gemini calls made by this work | 0 |

Screenshots: `~/Desktop/TRACE-screenshots/ui-redesign/before/` (32) and `.../after/` (80 pages at
1440/1280/1024/768/390 + `states/`: Decisions with an engine analysis at 4 widths, demo
overview, gallery, welcome, driver-link states). No page overflows horizontally.

## Known limits and follow-ups

- Three of the four Dribbble references could not be opened (bot protection); the design follows
  the main Horizon shot only.
- OpenFreeMap has no SLA: self-host or set `VITE_TRACE_MAP_STYLE_URL` before production (D-97).
- The local demo organization got its synthetic D-95 positions through the network API; other
  organizations show the labelled schematic map until positions are entered (depot form).
- The workspace run view and later guided/tour steps were restyled but only their first states
  were captured.
- `features/account/PracticeSignIn.tsx` still imports from `app/` (listed lint exception).
- Two-tenant browser e2e (`TRACE_E2E_TENANCY=1`, throwaway stack) was not rerun; the backend
  two-tenant and RLS suites were.
- Reviews needed: Aya 1 (owner of most touched UI), Aya 2 (evidence views, e2e spec, panel),
  sign-off on D-95/D-96/D-97.

## Contract change

D-95 (`Site.location`, optional, display only, hash-neutral) is **proposed**: generated files
committed through `make contracts`; Aya 1 and Aya 2 to sign off, Soultane informed.
