import { expect, test } from '@playwright/test'

// QA-02 (Aya 2): browser checks of the graph workspace on the dev-only fixture preview.
// Needs only the Vite dev server (`npm run dev`); data is labelled FIXTURE, not engine output.
// The full create-run -> select scenario -> scrub -> inspect smoke against the real API is in
// smoke.spec.ts once SYS-05 (API) and AI-05 (orchestrator) exist.
const PREVIEW = '/src/features/graph/preview/preview.html'

test.describe('graph workspace preview (fixtures)', () => {
  test.use({ viewport: { width: 1440, height: 900 } })

  test.beforeEach(async ({ page }) => {
    await page.goto(PREVIEW)
    await expect(page.getByRole('heading', { name: 'Graph workspace preview' })).toBeVisible()
  })

  test('labels fixture data and renders the whole base graph', async ({ page }) => {
    await expect(page.getByText('PREVIEW — labelled FIXTURE data')).toBeVisible()
    for (const id of ['T-07', 'L-12', 'L-14', 'L-25', 'L-30', 'SH-21', 'SH-50']) {
      await expect(page.getByTestId(`graph-node-${id}`)).toBeVisible()
    }
  })

  test('select scenario -> click node -> inspect -> scrub -> final state', async ({ page }) => {
    await page.getByRole('button', { name: /^Compound/ }).click()
    await expect(page.getByTestId('origin-badge')).toHaveText(/FIXTURE/)
    await expect(page.getByTestId('graph-node-T-07')).toHaveAttribute('data-status', 'ROOT')
    await expect(page.getByTestId('graph-node-L-30')).toHaveAttribute('data-status', 'DELAYED')
    // Scenario-only transfer edge shows its constraint.
    await expect(page.getByTestId('edge-constraints-e-L-14-L-30')).toContainText('Transfer · SH-21 · 20m')

    await page.getByTestId('graph-node-SH-21').click()
    const inspector = page.getByRole('complementary', { name: 'Inspector' })
    await expect(inspector.getByRole('heading', { name: 'SH-21' })).toBeVisible()
    await expect(inspector.getByRole('region', { name: 'Causal path' })).toContainText('ev-15')

    await inspector.getByRole('button', { name: 'ev-11' }).first().click()
    await expect(page.getByTestId('time-cursor')).toHaveText('11:30')
    await expect(page.getByTestId('graph-node-SH-21')).toHaveAttribute('data-status', 'NORMAL')

    await page.getByRole('button', { name: 'Final state' }).click()
    await expect(page.getByTestId('graph-node-SH-21')).toHaveAttribute('data-status', 'RECOVERED')
  })

  test('affected-only filter hides unaffected nodes', async ({ page }) => {
    await page.getByRole('button', { name: /^Compound/ }).click()
    await page.getByRole('checkbox', { name: 'Affected only' }).check()
    await expect(page.getByTestId('graph-node-SH-50')).toHaveCount(0)
    await expect(page.getByTestId('graph-node-SH-21')).toBeVisible()
  })

  test('keyboard: scrubber is operable with arrow keys', async ({ page }) => {
    await page.getByRole('button', { name: /^Compound/ }).click()
    const slider = page.getByRole('slider', { name: 'Simulation time' })
    await slider.focus()
    await page.keyboard.press('Home')
    await expect(page.getByTestId('time-cursor')).toHaveText('08:20')
    await page.keyboard.press('ArrowRight')
    await expect(page.getByTestId('time-cursor')).toHaveText('08:25')
  })
})
