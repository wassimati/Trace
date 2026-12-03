import { defineConfig } from '@playwright/test'

// Browser smoke tests (QA-02, owner: Aya 2). Not run in CI yet.
// First run: `npx playwright install chromium`, start `make dev`, then `npm run e2e`.
export default defineConfig({
  testDir: './e2e',
  use: { baseURL: process.env.TRACE_E2E_URL ?? 'http://localhost:5173' },
  reporter: 'list',
})
