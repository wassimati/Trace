# graph

Owner: **Aya 2** · Ticket(s): VIS-01, VIS-02 · Status: **implemented on fixtures** (awaiting real `/api/world/graph` + scenario data)

- `DependencyGraph.tsx` — React Flow + dagre (`layout.ts`, deterministic LR). Custom node card per kind; status shown by text + icon + colour (`status.ts`). DEPENDENCY edges list **every** constraint (`constraints.ts`, `ConstraintEdge.tsx`). Affected-only filter, fit view, click/keyboard selection.
- `story.ts` + `ChainSummary.tsx` — chain-reaction UX: pure node roles (root / chain / context) and plain-language counts from engine statuses only (no estimates). The graph opens on the chain (`affectedOnly` defaults to true), badges the root "Started here", dims background nodes and edges, and falls back to the whole network while nothing is affected.
- `kinds.ts` + `MapKey.tsx` — one vocabulary with the guided view (Truck / Route / Shipment): every node label starts with what it is ("Route L-12 …"), shorthand such as "reefer" is spelled out, and a "How to read" key explains ids and arrows.
- `compare.ts` + `CompareFutures.tsx` + `QuickFixVsTrace.tsx` — Quick fix vs TRACE: the feasible greedy plan (or no action, when greedy is the recommendation) next to the recommended plan, replayed on one shared clock ("Play both days"). Both graphs show the same boxes with one shared layout (invisible placeholders for scenario-only boxes), so every box sits in the same place on both sides. All figures come from `ScenarioMetrics`. `QuickFixVsTrace` needs only the run id, reuses the workspace query keys, and is lazy-loaded by the workspace and guided step 3 (Aya 1's pages, mounted with her agreement).
- `overlay.ts` — base `WorldGraph` + `ScenarioDetail` (node/edge overlay, `added_nodes`/`added_edges`) + time-cursor override.
- `AnalysisWorkspace.tsx` — graph + inspector + replay + evidence for one active scenario. **Aya 1 mounts it** in the incident workspace and drives `useWorkspace().selectScenario(id)` from the Scenario Lab.
- `OriginBadge.tsx` — labels FIXTURE / FAKE_ENGINE results.
- `preview/preview.html` — DEV-ONLY fixture preview: `npm run dev`, open `/src/features/graph/preview/preview.html`. Not in the production build.
- Tests: `graph.test.tsx`, `AnalysisWorkspace.test.tsx` (`npx vitest run src/features`).
