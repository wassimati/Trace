# graph

Owner: **Aya 2** · Ticket(s): VIS-01, VIS-02 · Status: **implemented on fixtures** (awaiting real `/api/world/graph` + scenario data)

- `DependencyGraph.tsx` — React Flow + dagre (`layout.ts`, deterministic LR). Custom node card per kind; status shown by text + icon + colour (`status.ts`). DEPENDENCY edges list **every** constraint (`constraints.ts`, `ConstraintEdge.tsx`). Affected-only filter, fit view, click/keyboard selection.
- `overlay.ts` — base `WorldGraph` + `ScenarioDetail` (node/edge overlay, `added_nodes`/`added_edges`) + time-cursor override.
- `AnalysisWorkspace.tsx` — graph + inspector + replay + evidence for one active scenario. **Aya 1 mounts it** in the incident workspace and drives `useWorkspace().selectScenario(id)` from the Scenario Lab.
- `OriginBadge.tsx` — labels FIXTURE / FAKE_ENGINE results.
- `preview/preview.html` — DEV-ONLY fixture preview: `npm run dev`, open `/src/features/graph/preview/preview.html`. Not in the production build.
- Tests: `graph.test.tsx`, `AnalysisWorkspace.test.tsx` (`npx vitest run src/features`).
