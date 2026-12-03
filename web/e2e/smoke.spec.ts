import { expect, test } from '@playwright/test'

// QA-02 (Aya 2): extend into the full run workflow once the API is implemented.
test('foundation page loads and reaches the backend', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'TRACE' })).toBeVisible()
  await expect(page.getByText('Backend reachable')).toBeVisible()
})
