# V2 release readiness (staging) — checklist, 2026-12-12

Verdict: **not ready to deploy today; ready for review.** The code is tested and runs end to
end locally; what is missing is human: reviews and merges into `develop`, the login provider
choice, and creating the free accounts. Steps: `staging-checklist.md` → `v2-staging-runbook.md`.

## A. Review and merge gates (human)

| Item | Status |
|---|---|
| #46 completion (AI endpoints, org UI, #40/D-85) | CI green, **0 reviews** |
| #48 contracts D-89 + migration 0010 (stacked on #46) | CI green, **0 reviews**; contract sign-off by Aya 1, Aya 2, Soultane (issue #49) |
| #47 AI-08 budget split (D-88) | CI green, **0 reviews** (Soultane); its commits are also in #50 |
| #50 AI-assisted analysis, shared budget (D-90..D-92), migration 0011 | CI green, **0 reviews**; D-91 contract sign-off (issue #49) |
| #51 consolidated RC: audit fixes, AI-09 harness, staging docs, completed V2 screens, SSE/identity fixes, review fixes RES-03/05/06/07 and AI-11 (D-94) | **0 reviews**; declares Aya 1, Aya 2 and Soultane files; D-93 (Aya 1) and D-94 (Soultane, Aya 1, Aya 2) contract sign-off |
| #14 ENG-07 positioning (FX-06) | CI green, **0 reviews**, needs contract approval + Aya 2's oracle |
| Release PR `develop` → `main` (only to get `staging-db.yml` on `main`) | not opened; laptop preflight is the documented fallback |
| Reviews assigned to Wassim (RES-01/02/03/05/06/07/08, TEN-02, AI-11) | Wassim's own review; not done on his behalf |

## B. Verified locally (this branch, 2026-12-12)

- [x] Backend unit 570 passed (12-12 evening, @2508f25); PostgreSQL: identity, tenancy, platform,
      resilience, network, imports, notifications, integrations together 413 passed
- [x] Web vitest 410/410 (the long mock-mode flow tests can time out under full-suite load; they
      pass alone and on the rerun), typecheck, build, `make contracts-check`, `make lint`
- [x] V2 journey 57/57 on the full stack (Keycloak, PostgreSQL 16, cpu/io workers, Vite),
      including My Plan compared with the stored recommendation (D-94)
- [x] Alert rules: `promtool check rules/config` SUCCESS; loaded by the local Prometheus (10 rules,
      the daily-budget rule correctly firing at 20/20)
- [x] Browser workflows 18/18: org map, sidebar, check-only import, outside data, analysis with
      live progress, safety margins, job cancel, driver link created and confirmed, member names
- [x] Two-tenant isolation in the journey and in every PG suite; app role NOBYPASSRLS, not owner
- [x] Migrations up to 0011 applied to the local stack's database by the compose `migrate` service (migration role); every PG test run migrates a fresh database from 0001
- [x] Product audit: 0 errors / failed calls on 27 routes × 2 widths; 3 defects fixed
- [x] AI: fallback labelled, never "live" without a model; budget refusal before provider contact
- [x] Replay of a stored analysis IDENTICAL (`scripts/replay_analysis.py`)

## C. Staging configuration decisions (already taken)

- [x] D-85: `TRACE_ORG_CREATOR_APPROVAL_LIMIT_MINOR=500000` (€5,000), synthetic staging only
- [x] D-87: no hosted Gemini (no `GEMINI_API_KEY`, `TRACE_LLM_ENABLED` unset on Render)
- [x] Neon Free + Render Free, separate Render workspace, Auto-Deploy off, branch `develop`
- [x] No Redis, Kafka or paid add-on; `main` and `trace-demo` untouched
- [ ] Login provider: Zitadel Cloud or Auth0 (Aya 1) — exact steps in the runbook §3

## D. Accepted gaps for staging (documented, not blockers)

- Inviting a member by e-mail (adding one needs their user id); see the audit's follow-up
- Fixed on #51 since the review drafts (owners to review): RES-03 priced-hold margins,
  RES-05 cheapest marker and permission note, RES-06 markers, RES-07 alert rules, AI-11
  comparison (D-94, proposed). Still open: RES-03 up-front wiring budget refusal (Aya 2's
  algorithm), RES-05 "90 minutes" not in VulnerabilityReport (contract gap), TEN-02 provider
  choice and L-2/L-3, RES-01 FX sign-offs
- Login provider comparison done (`auth-provider-comparison.md`, Zitadel recommended); a human
  must sign up and confirm no payment card is asked
- AI-08 incomplete (7/18 valid), AI-09 not run: no AI quality claim anywhere
  (`docs/ai/quota-plan.md`)
- Backup/restore drill (PLT-08) in review; Neon's own point-in-time restore covers staging
- `/metrics` off on Render (no scraper on Free)

## E. Go/no-go for the staging deploy

Go when: A has at least #46 (ideally #48 + #50) approved and merged into `develop`, C's login
provider exists, and the runbook §2 preflight says PASS on Neon. Then runbook §4 and the
checklist §5 checks. Anything failing there: stop, do not change data or settings by hand,
report.
