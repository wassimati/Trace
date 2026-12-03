# TRACE web

React 19 + Vite 8 + TypeScript 5.9 (strict) + Tailwind 4 + shadcn/ui.

```bash
npm ci
npm run dev          # http://localhost:5173, proxies /api -> http://localhost:8000
npm run lint && npm run typecheck && npm test && npm run build
```

- API types are generated: `src/api/generated/openapi.ts` (run `make contracts` from the repo root).
- Mock mode: `VITE_TRACE_DATA_MODE=mock` in `web/.env.local` (labelled fixtures, never for the demo).
- Design tokens: `src/styles/tokens.css` — see [../docs/ui.md](../docs/ui.md).
