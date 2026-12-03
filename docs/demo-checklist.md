# Demo checklist: T-07, from the incident to the proof card

Owner: Aya 1 (FE-06). The exact clicks for the P0 scenario. Rehearsal only until the API exists.

> **Mock mode is for rehearsal, never for the submitted demo or video** ([demo.md](demo.md)).
> In mock mode every number is a labelled `FIXTURE` value from the playbook's hand
> calculations, not engine output. Once the API serves runs, run the same clicks without the
> mock flag; only `ENGINE` results may be shown to judges.

## Setup (rehearsal in mock mode)

1. `echo VITE_TRACE_DATA_MODE=mock > web/.env.local`, then `make frontend`.
2. Open <http://localhost:5173>. Check the **MOCK MODE** banner under the header.
   (A production build ignores the flag and never contains mock data.)

## Main path (about 1 minute)

1. Click **New incident** in the header.
2. Click **Load demo incident**. The text reads "T-07 failed its pre-departure refrigeration
   check at 08:20. Repair needs about 90 minutes."
3. Select **Hybrid** (the fixture run includes an LLM proposal), then click **Analyse incident**.
4. The workspace opens on `/workspace/run-0001`. The **Trace** builds step by step: run started,
   incident parsed, impact computed, plans proposed and evaluated.
5. Point at the red **Plan rejected** step: "Proposed by the LLM · rejected by the engine",
   reason "SH-21 requires a reefer; T-05 is DRY.", code `REEFER_REQUIRED`.
6. When **Run completed.** appears, click **Compare in Scenario Lab** under "Evaluated scenarios".
7. In the **Scenario Lab**, read the green box: the recommended compound plan, its headline,
   rank and cost difference vs no action. Show the columns side by side: no action (reference),
   compound (Recommended), greedy (Feasible · ranked lower), LLM (Infeasible, no cost shown).
8. Click the **LLM: T-05 replaces T-07 on L-12** column header: the **Proof card** shows the
   rejection and no cost.
9. Click the **Compound: transfer SH-21, hold L-30, T-05 runs L-12** column header: the proof
   card shows the three actions in order, evidence `ev-11`, `ev-12`, `ev-15`, the assumptions,
   and "Best of the 4 scenarios compared by the engine, not proven best overall."

## Optional: ambiguous input (about 30 seconds)

1. **New incident** → type "The reefer at North broke down at 08:20" → **Analyse incident**.
2. The workspace (`/workspace/run-0002`) shows **Clarification needed** with the candidates
   T-02, T-03, T-07. The trace ends with "Clarification needed".
3. Choose **T-07**, check "Text that will be sent", click **Start new run with this answer**.
   A new run starts and completes as in the main path.

## Before recording

- Remove `web/.env.local` (or set `VITE_TRACE_DATA_MODE=api`) and confirm the banner is gone.
- Confirm every result shows origin `ENGINE`, not `FIXTURE`.
