import { defineConfig } from '@playwright/test'

// Browser tests (owner: Aya 2). First run: `npx playwright install chromium`.
// - dev (QA-02, default): `make dev`, then `npm run e2e`. Includes the fixture preview page.
// - real-api (RES-08): TRACE_E2E_REAL=1 against the production image, never mocks. CI builds
//   the Docker image, runs it on :8000 and sets TRACE_E2E_URL=http://localhost:8000.
const realApi = process.env.TRACE_E2E_REAL === '1'

export default defineConfig({
  testDir: './e2e',
  use: { baseURL: process.env.TRACE_E2E_URL ?? (realApi ? 'http://localhost:8000' : 'http://localhost:5173') },
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  projects: realApi
    ? // The preview page is a dev-only fixture screen, so it is not part of the image test.
      [{ name: 'real-api', testMatch: /(real-api|smoke)\.spec\.ts/, retries: process.env.CI ? 1 : 0 }]
    : [{ name: 'dev', testIgnore: /real-api\.spec\.ts/ }],
})
