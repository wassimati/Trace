# V2 product audit (2026-12-12, running local stack)

Method: real Keycloak login (admin `dana`), every route of `web/src/app/router.tsx` (27 incl.
the six network tabs) at 1400 px and 390 px, headless Chrome: page errors, console errors,
failed `/api/` calls, placeholder text, sideways overflow, unnamed controls, dead links. Plus
the V2 journey (56/56 checks: import → activate → incident → analysis → AI-assisted analysis →
why-not → attribution → my plan → copilot → approval → stale check → N-1 → robustness →
isolation), a browser check of the AI-assisted analysis, Grafana/Prometheus queries, and direct
calls of the endpoints that have no UI. Synthetic data; no Gemini request.

## Clean

- 0 page errors, 0 console errors, 0 failed API calls on all 27 routes, both widths.
- No placeholder, "coming soon", `NaN`/`undefined` text; no dead links or broken images.
- All 42 catalogued endpoints implemented; Prometheus scrapes the API and both workers;
  Grafana "TRACE API" has the AI row; budget gauge 20/20 matches PostgreSQL.

## Fixed in #51 (genuine defects)

| Defect | Effect | Fix |
|---|---|---|
| Header on phones | "Report incident" at x = 542 on a 390 px screen; every page scrolled sideways | labels screen-reader-only below sm/md |
| Members: empty approval limit shown as "No limit" / "Empty = no limit" | contradicts D-85 and the server (empty = may not approve) | "Cannot approve" / "Empty = cannot approve plans" |
| `/ai` table caption | page 108 px wider than a phone | scroll box `relative` |

## Planned V2 features without a frontend (API works; owners decide)

| Feature | API (checked) | UI owner |
|---|---|---|
| **Safety envelope** (RES-03, D-89) | `POST /analyses {kind: safety_envelope, plan}` + `GET /safety-envelope` (404 until one has run) | Aya 2 (Resilience page) |
| Driver acknowledgement links (TEN-08) | create/list/revoke links: 200; the driver page `/ack` exists | Aya 1 (Decisions, after approval) |
| Cancel a running job (PLT-03) | `POST /jobs/{id}/cancel` | Aya 1 |
| Validate a snapshot before building (PLT-02) | `POST /snapshots:validate` (422 on bad input) | Aya 1 (Data page) |
| Integrations status, fuel prices (PLT-09) | 200 (providers DISABLED, licence unverified) / needs `country` | Aya 1 (optional for V2) |
| Live job progress (SSE) on Decisions | `GET /jobs/{id}/events`: 200, events stream | Aya 1 (polls once a second today) |

## Usability and consistency (no defect, owners decide)

- **No map of the organization's own network:** `NetworkMap` is drawn only for the demo
  network; signed-in organizations see counts only (Aya 1 / Aya 2 graph).
- **Legacy V1 pages reachable while signed in:** `/guided`, `/incident`, `/workspace` show the
  fictional "Semicolon Logistics" fleet with "Demo mode off" (not in the sidebar, but linked
  from the 1-minute demo). Either label them as the demo or hide them for organizations.
- **Sidebar:** Impact, Plans and Proof all open the same Decisions page; Resilience, Data and
  Members have no sidebar entry (reached via Overview cards / Your team); on Network and Data
  pages the highlighted item is "Your team", not Fleet/Shipments/Hubs.
- **Members list shows user ids** (`efa4d0b9…`) instead of names; adding a member needs the
  other person's user id (no invitation by e-mail). `MembershipView` has no display name: a
  contract addition (identity, Aya 1 + Wassim) if wanted.
- **Data page:** unstyled native file input; no "validate" step before "Build".
- **Weak spots card** on Overview wraps driver names onto two lines at 1400 px.

## Follow-up, same day: what #51 now completes

Checked in a real browser (Keycloak login, real API, PostgreSQL, workers; 18/18 checks, no
failed API call) and by tests (web 410, backend unit 566, PostgreSQL identity/tenancy/jobs 68).

| Finding above | Now |
|---|---|
| Safety envelope without UI | "Check safety margins" for the recommended plan on Decisions (progress, cancel); latest envelope on Resilience. Engine figures only. |
| Acknowledgement links | Per approved decision: create (link shown once, token in the fragment), states, revoke. Browser-checked end to end, including the driver confirming. |
| Job cancel, live progress | Cancel + Server-Sent Events progress on Decisions and Resilience; a cancelled or failed run no longer blocks the next start (`startLive`). |
| Snapshot validation, file input | "Check only" on Data (nothing saved); styled file input. |
| Integrations, fuel prices | "Outside data" on Data: provider states (admins), stored prices per country; synthetic values labelled. |
| No network map for organizations | Overview draws the organization's own sites, roads and trucks (schematic, deterministic, text fallback). |
| Legacy demo pages in org mode | A notice on /guided, /incident, /workspace, /ai: fictional company, link to the org's decisions. |
| Sidebar | Decisions, Resilience, Data entries; Impact/Plans/Proof (one page) removed from the menu, old links still work; the highlight follows the open org page. |
| Members shown as ids | Names (D-93, proposed contract addition; ids remain as tooltip). Inviting by e-mail is still not possible: adding a member needs their user id. |

Still open (owners decide): invitations by e-mail (identity, Aya 1); the Overview "Weak spots"
line wrap; the hardcoded "90 minutes" in the weak-spot note (not in the report contract).
