import { expect, test } from '@playwright/test'

// QA-02 (Aya 2): the Overview (which replaced the foundation page) loads and reaches the
// backend: the system status line reports the engine from /api/health.
// Integration note: Aya 1's welcome Home has a sentence as its h1, so "this is TRACE" is checked
// on the page title and the welcome line instead of the h1.
test('overview loads and reaches the backend', async ({ page }) => {
  // Welcome page (Aya 1's rebuild): no 'Welcome to TRACE' line any more; its h1 names TRACE.
  await page.goto('/')
  await expect(page).toHaveTitle(/TRACE/)
  await expect(page.getByRole('heading', { level: 1 })).toContainText('TRACE')
  // The system status line moved to the Overview, which needs a (practice) sign-in.
  await page.goto('/signin')
  await page.getByRole('button', { name: /^Sign in as Dana/ }).click()
  await page.waitForURL(/\/overview$/)
  const status = page.getByRole('region', { name: 'System status' })
  await expect(status).toContainText('Engine ready')
  await expect(status).not.toContainText('Backend unreachable')
})
