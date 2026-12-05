import { expect, test } from '@playwright/test'

// QA-02 (Aya 2): the Overview (which replaced the foundation page) loads and reaches the
// backend: the system status line reports the engine from /api/health.
test('overview loads and reaches the backend', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toContainText('TRACE')
  const status = page.getByRole('region', { name: 'System status' })
  await expect(status).toContainText('Engine ready')
  await expect(status).not.toContainText('Backend unreachable')
})
