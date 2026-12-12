# V2 private staging: your manual checklist (2026-12-12)

The steps that only a human can do, in order. The exact values are in
[v2-staging-runbook.md](v2-staging-runbook.md). Nothing here costs money: Neon Free and
Render Free only, no card, no paid add-on. Nothing becomes public: staging stays unlisted, sign-in
is required, and `main` and the V1 demo (`trace-demo`) are untouched.

## 0. Gate: do not start before these are true

- [ ] #46 approved by Soultane, Aya 1 and Aya 2, CI green, merged into `develop`.
- [ ] Optional, in order: #48 (D-89, migration 0010), #50 (AI-assisted analysis, shared AI
      budget, migration 0011), #51 (audit fixes, AI-09 harness) approved and merged; #47's
      commits are inside #50. Without #48 staging runs the 41/42 build (`/safety-envelope` 501).
- [ ] Aya 1 has chosen the hosted login provider (TEN-02: Zitadel Cloud or Auth0, Free plan).
- [ ] Release PR `develop` → `main` reviewed (team decision), **or** you accept running the
      database check from your laptop (runbook §2.3) because the manual workflow only appears once
      `staging-db.yml` (#18) is on `main`.

## 1. Neon (about 10 min): runbook §1

- [ ] Free plan, project `trace-staging`, PostgreSQL 16, Frankfurt, 0.25 CU, scale-to-zero.
- [ ] Two passwords from your password manager (never in chat, issues or files).
- [ ] SQL editor: create `trace_migrator` and `trace_app` (NOBYPASSRLS) exactly as in the runbook.
- [ ] Try `ALTER ROLE trace_migrator BYPASSRLS;` and note whether Neon allows it.
- [ ] Build both **direct** (not pooled) `postgresql+psycopg://…?sslmode=require` URLs.

## 2. Database check and migrations (about 5 min): runbook §2

- [ ] GitHub → Settings → Environments → `staging` (you as required reviewer) → secrets
      `TRACE_STAGING_MIGRATION_DATABASE_URL`, `TRACE_STAGING_DATABASE_URL`.
- [ ] Run the preflight (workflow or laptop command), then `alembic upgrade head` with the
      migration URL, then the preflight again. Every line PASS; migration head as in the runbook.

## 3. Login provider (about 10 min): runbook §3

- [ ] One confidential web client, PKCE, scopes `openid profile email`.
- [ ] Redirect URI `https://<staging service>.onrender.com/api/v2/auth/callback`.
- [ ] Two or three test users (synthetic names); no real customer accounts.

## 4. Render (about 15 min): runbook §4

- [ ] A **separate** workspace from the V1 demo (Free hours are per workspace).
- [ ] Web Service from `develop`, Docker, Free, Frankfurt, **Auto-Deploy off**,
      command `sh /app/ops/staging/start.sh`, health check `/api/health`.
- [ ] Environment exactly as in the runbook table, including
      `TRACE_ORG_CREATOR_APPROVAL_LIMIT_MINOR=500000` (€5,000, synthetic staging only).
- [ ] Do **not** set: `GEMINI_API_KEY`, `TRACE_LLM_ENABLED=true`, `TRACE_MIGRATION_DATABASE_URL`,
      `TRACE_DEV_AUTH`, record/replay paths, Redis, Kafka, any paid add-on.
- [ ] Manual Deploy of the exact commit you migrated in step 2.

## 5. Check (about 10 min): runbook §4.6

- [ ] `/api/health` and `/api/v2/health` answer 200; the health page lists 41/42 (42/42 with #48).
- [ ] Sign-in redirects to the provider and back.
- [ ] Import → activate → incident → analysis → approval with a test user. The approval works up
      to €5,000 for the organization's creator and is refused above that.
- [ ] AI panels show "Read by fixed rules (no AI model involved)"; with #50, "Find fixes with
      AI" says no model is set up and shows TRACE's own plans: the expected staging state.
- [ ] On a phone: the header shows the "Report incident" icon, no sideways scrolling (#51).
- [ ] Do not post the URL publicly. Share it only with the team.

## Not part of staging (local only)

Live Gemini: `gemini-local.md` (free tier, key only in your local `.env`, 20 requests/day).
Hosted use waits for the terms check recorded in D-87.
