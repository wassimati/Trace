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

  test('fit view keeps every node fully inside the canvas', async ({ page }) => {
    const canvas = page.locator('.react-flow')
    const nodes = page.locator('[data-testid^="graph-node-"]')
    const assertAllInside = async () => {
      // Let the post-measure / resize refit settle.
      await expect(async () => {
        const c = (await canvas.boundingBox())!
        const count = await nodes.count()
        expect(count).toBeGreaterThan(0)
        for (let i = 0; i < count; i++) {
          const b = (await nodes.nth(i).boundingBox())!
          expect(b.x).toBeGreaterThanOrEqual(c.x - 0.5)
          expect(b.y).toBeGreaterThanOrEqual(c.y - 0.5)
          expect(b.x + b.width).toBeLessThanOrEqual(c.x + c.width + 0.5)
          expect(b.y + b.height).toBeLessThanOrEqual(c.y + c.height + 0.5)
        }
      }).toPass({ timeout: 5000 })
    }
    await assertAllInside()
    await page.getByRole('button', { name: /^Compound/ }).click()
    await page.getByTestId('graph-node-SH-21').click()
    await assertAllInside()
    await page.getByRole('checkbox', { name: 'Affected only' }).check()
    await assertAllInside()
  })

  test('compound shows T-05 -> L-12 and actual L-30 times', async ({ page }) => {
    await expect(page.locator('[data-id="e-T-07-L-12"]')).toHaveCount(1)
    await page.getByRole('button', { name: /^Compound/ }).click()
    await expect(page.locator('[data-id="e-T-05-L-12"]')).toHaveCount(1)
    await expect(page.locator('[data-id="e-T-07-L-12"]')).toHaveCount(0)
    await expect(page.getByTestId('node-actual-L-30')).toHaveText('11:35–13:15')
    await expect(page.getByTestId('node-planned-L-30')).toHaveText('planned 11:20–13:00')
  })

  test('keyboard: scrubber is operable with arrow keys', async ({ page }) => {
    await page.getByRole('button', { name: /^Compound/ }).click()
    const slider = page.getByRole('slider', { name: 'Simulation time' })
    await slider.focus()
    // Home = the 5-minute lead-in before the first event (08:20), as in "Play the day".
    await page.keyboard.press('Home')
    await expect(page.getByTestId('time-cursor')).toHaveText('08:15')
    await page.keyboard.press('ArrowRight')
    await expect(page.getByTestId('time-cursor')).toHaveText('08:20')
  })
})

test.describe('graph canvas theme', () => {
  test.use({ viewport: { width: 1440, height: 900 }, colorScheme: 'dark' })

  test('stays light (the canvas token) even when the OS prefers dark mode', async ({ page }) => {
    await page.goto(PREVIEW)
    const flow = page.locator('.react-flow')
    await expect(flow).toBeVisible()
    const style = await flow.evaluate((el) => {
      const cs = getComputedStyle(el)
      // the light canvas token, resolved by the browser (design system: --trace-background)
      const probe = document.createElement('div')
      probe.style.backgroundColor = 'var(--trace-background)'
      document.body.append(probe)
      const canvas = getComputedStyle(probe).backgroundColor
      probe.remove()
      return { bg: cs.backgroundColor, scheme: cs.colorScheme, canvas }
    })
    expect(style.bg).toBe(style.canvas)
    expect(style.bg).toBe('rgb(246, 247, 246)') // #F6F7F6, light
    expect(style.scheme).toBe('light')
    const controlBg = await page
      .locator('.react-flow__controls-button')
      .first()
      .evaluate((el) => getComputedStyle(el).backgroundColor)
    expect(controlBg).toBe('rgb(254, 254, 254)')
  })
})

test.describe('Play the day', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto(PREVIEW)
  })

  test('plays from before the breakdown, lights up the root cause, and can be paused', async ({ page }) => {
    await page.getByRole('button', { name: /^Compound/ }).click()
    const play = page.getByTestId('play-day')
    await play.click()
    await expect(page.getByTestId('time-cursor')).toHaveText('08:15')
    await expect(page.getByTestId('graph-node-T-07')).toHaveAttribute('data-status', 'NORMAL')
    await expect(page.getByTestId('time-cursor')).toHaveText('08:20', { timeout: 3000 })
    await expect(page.getByTestId('graph-node-T-07')).toHaveAttribute('data-status', 'ROOT')
    await play.click()
    await expect(play).toHaveText('Play the day')
    const pausedAt = await page.getByTestId('time-cursor').textContent()
    await page.waitForTimeout(1500)
    await expect(page.getByTestId('time-cursor')).toHaveText(pausedAt ?? '')
    expect(await page.evaluate(() => window.scrollY)).toBe(0)
  })
})
