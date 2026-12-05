# Judging walkthrough (INT-02)

Owner: Aya 1 (product narrative). All four contributors review it. This page shows a judge
where to click and what to check, in about ten minutes. It contains no figures: every number
you see comes from the running app, and each result shows its origin (`ENGINE`,
`FAKE_ENGINE` or `FIXTURE`).

**Where:** the public URL is given in the submission form. The online deployment is PLT-07
(Wassim). Until it is live, run the app locally (see the last section).

## 1. The recovery demo (about 4 minutes)

Only **Home** and the **Demo** tour are open without an account. Everything else needs you to
sign in: open **Your team** and sign in, or press **Try it with sample data** (practice mode,
no setup). Section 2 has the details.

1. **Home** says what TRACE does in one sentence. **Demo** plays the one-minute tour.
2. **Report a breakdown**: declare the demo incident (a truck breaks down). TRACE replays
   the knock-on effects, compares "do nothing" and the quick fix with its own recovery plans,
   and recommends the best plan it evaluated.
3. **Workspace**: the same run in detail. You get the network graph, the timeline, the
   inspector (why each shipment is late or on time) and the scenarios side by side.
4. **The AI, honestly**: the latest benchmark comes from the API, plus what the AI did in
   this run. Its ideas are proposals that the deterministic engine checks. The page says
   plainly where the AI did not help.

What to check: the origin label on results. In local development a yellow **MOCK MODE**
bar appears whenever fixtures are shown. The submitted demo never uses mock mode.

## 2. Teams, data and approval (about 5 minutes)

Open **Your team**.

- **With the platform switched on** (PostgreSQL and a login provider): press **Sign in**.
  On the login page choose **Register** to create your own account.
- **Without it**: press **Try it with sample data**. Practice mode is labelled on every
  screen and kept only in your browser tab. Sample import reports are the real checker's
  saved answers.

Then:

1. **Create organization** (your team). You become its admin.
2. **Manage members**: add a person with a role (Admin, Planner, Approver or Viewer), an
   optional depot scope and an optional approval limit. In practice mode the sample people
   are Omar, Sam and Lea.
3. **Network**: depots, trucks, drivers, roads, trips and shipments. Edit a record. If
   someone else changed it in the meantime, the save is refused and you reload. Nothing is
   silently overwritten.
4. **Data**: import a file.
   - The good sample creates a snapshot (a fixed version of the network).
   - The sample with mistakes lists every problem in plain words, and nothing is saved.
   - Press **Switch on** to make a snapshot the one that analyses use.
5. **Decisions** (needs the real engine, so not available in practice mode): report a
   breakdown, press **Find fixes**, and approve a plan. If the network changed after the
   check, **Approve** is blocked until you press **Check again**. Approving sends nothing to
   drivers automatically.
6. **Driver links**: a planner gives each driver of an approved plan a link. The driver
   opens it without logging in and presses **I got it**. A link works for one plan and one
   driver, and it expires. Until the team agrees on an API endpoint, links are created from
   the command line: `python -m app.notifications` (see `docs/decisions.md`, TEN-08).

What to check: a second team never sees the first team's data. The database enforces this
(row-level security), and tests prove it.

## 3. What we claim, and what we do not

| We claim (with evidence in the repo) | We do not claim |
|---|---|
| Deterministic, reproducible simulation checked against independent hand calculations | "Optimal": the search is bounded |
| Every AI proposal is verified by the engine before it can be recommended | "The AI finds better recoveries": the benchmark does not show that |
| Results on synthetic data | Real-world savings, market size or being "first" |
| Each team's data is isolated in the database | A "digital twin": there is no live synchronisation |

## 4. Run it locally

```bash
make setup   # once
make dev     # backend :8000 + frontend :5173
```

Open http://localhost:5173. The recovery demo and practice mode work with only this.
Real accounts also need PostgreSQL and Keycloak through Docker. The steps are in
`docs/identity-local.md`.
