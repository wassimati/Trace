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
| C | Overview, Network & fleet, Decisions | see below |
| D | Resilience, AI transparency, Data, Members/Account, sign-in, driver ack, demo pages | see below |
| E | Responsive/a11y pass, lazy routes, full regression, after screenshots, docs | see below |

## Contract change

D-95 (`Site.location`, optional, display only, hash-neutral) is **proposed**: generated files
committed through `make contracts`; Aya 1 and Aya 2 to sign off, Soultane informed.
