import { expect, test, type Page, type Response } from '@playwright/test'

/**
 * RES-08 (Aya 2): the demo end to end against the real production app (the Docker image in
 * CI), never against mocks. Runs only in the `real-api` project: TRACE_E2E_URL points at the
 * image (API and built SPA on one origin).
 *
 * Guard: every /api response is recorded. The test fails if any result carries an origin
 * other than ENGINE (FIXTURE or FAKE_ENGINE means a fallback), if an endpoint answers 5xx or
 * 501, if the browser loads the mock module, or if the page shows a FIXTURE label. Numbers on
 * screen are compared with the API's own response, so the test never hard-codes a cost.
 */

interface Recorded {
  url: string
  status: number
  origins: string[]
}

interface Scenario {
  scenario_id: string
  source: string
  feasible: boolean
  metrics: { objective_eur: number }
}

interface RunJson {
  run_id: string
  status: string
  baseline?: Scenario | null
  candidates?: Scenario[]
  recommendation?: { scenario_id: string } | null
}

const eur = new Intl.NumberFormat('en-IE', { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 })

/** Result origins (ResultOrigin). A leg's "origin" is a site id and is not one of these. */
const RESULT_ORIGINS = new Set(['ENGINE', 'FAKE_ENGINE', 'FIXTURE'])

/** Every result origin anywhere in a JSON body. */
function originsIn(body: unknown, found: string[] = []): string[] {
  if (Array.isArray(body)) for (const v of body) originsIn(v, found)
  else if (body && typeof body === 'object') {
    for (const [k, v] of Object.entries(body)) {
      if (k === 'origin' && typeof v === 'string' && RESULT_ORIGINS.has(v)) found.push(v)
      else originsIn(v, found)
    }
  }
  return found
}

function watchApi(page: Page) {
  const responses: Recorded[] = []
  /** Latest JSON body per API path, as the app itself received it. */
  const bodies = new Map<string, unknown>()
  const assetsLoaded: string[] = []
  const pending: Promise<void>[] = []
  page.on('request', (r) => {
    if (r.resourceType() === 'script') assetsLoaded.push(r.url())
  })
  page.on('response', (r: Response) => {
    const url = new URL(r.url())
    if (!url.pathname.startsWith('/api/')) return
    pending.push(
      (async () => {
        let origins: string[] = []
        if ((r.headers()['content-type'] ?? '').includes('application/json')) {
          const body: unknown = await r.json().catch(() => null)
          bodies.set(url.pathname, body)
          origins = originsIn(body)
        }
        responses.push({ url: url.pathname, status: r.status(), origins })
      })(),
    )
  })
  return {
    responses,
    bodies,
    /** The fallback guard: call at the end of every test. */
    async assertNoFallback() {
      await Promise.all(pending)
      expect(responses.length, 'the app made API calls').toBeGreaterThan(0)
      const broken = responses.filter((r) => r.status >= 500 || r.status === 501)
      expect(broken, 'no API call failed or answered 501').toEqual([])
      const fallbacks = responses.filter((r) => r.origins.some((o) => o !== 'ENGINE'))
      expect(fallbacks, 'every result came from the engine (no FIXTURE / FAKE_ENGINE)').toEqual([])
      expect(responses.flatMap((r) => r.origins), 'at least one engine result was shown').toContain('ENGINE')
      expect(assetsLoaded.filter((u) => /mockApi|mocks\//.test(u)), 'mock module never loaded').toEqual([])
      await expect(page.getByText(/FIXTURE|FAKE.ENGINE/)).toHaveCount(0)
    },
  }
}

/** The run as the app last fetched it, once the engine has finished it. */
async function finishedRun(bodies: Map<string, unknown>, runId: string): Promise<RunJson> {
  const latest = () => bodies.get(`/api/runs/${runId}`) as RunJson | undefined
  await expect.poll(() => latest()?.status, { timeout: 60_000 }).toBe('COMPLETED')
  return latest()!
}

/**
 * Integration note (Aya 1's TEN-01): the app shell asks the server who is signed in, and the guided
 * pages need an account. This image has no OIDC configured, so `/api/v2/me` honestly answers 503
 * DISABLED until someone signs in. The tests sign in with the practice account first (local sample
 * identity, no server call; the guard below is unchanged and still sees every engine call), then
 * start watching the API.
 */
async function signInWithPracticeAccount(page: Page) {
  // Aya 1's UI rebuild: practice sign-in is /signin, one button per sample person; it opens /overview.
  await page.goto('/signin')
  await page.getByRole('button', { name: /^Sign in as Dana/ }).click()
  await page.waitForURL(/\/overview$/)
}

test.describe('real API, production build', () => {
  test('health reports the real engine', async ({ request }) => {
    const res = await request.get('/api/health')
    expect(res.status()).toBe(200)
    const body = await res.json()
    expect(body.engine_ready).toBe(true)
  })

  test('demo incident: guided flow, quick fix vs TRACE and expert view show engine results', async ({ page }) => {
    test.setTimeout(120_000)
    await signInWithPracticeAccount(page)
    const api = watchApi(page)

    // Overview (formerly Home, Aya 1's rebuild): the engine is reachable.
    await page.goto('/overview')
    await expect(page.getByRole('region', { name: 'System status' })).toContainText('Engine ready')

    // Demo: the live demo run on the engine. Integration note: Aya 1's redesign moved the demo
    // numbers from Home to the result slide of the one-minute demo, with its own origin line.
    await page.goto('/demo')
    await page.getByRole('button', { name: /Slide 4: The result/ }).click()
    await expect(page.getByText('Computed by the simulation engine for this breakdown.')).toBeVisible({
      timeout: 60_000,
    })

    // Guided flow: report the demo incident and let the engine analyse it.
    await page.goto('/demo')
    await page.getByRole('button', { name: /Slide 5: Your turn/ }).click()
    await page.getByRole('link', { name: /Try this example step by step/ }).click()
    await page.getByRole('button', { name: 'Check this incident' }).click()
    await page.waitForURL(/\/guided\/run-[^/]+\/happened/)
    const runId = /\/guided\/(run-[^/]+)\//.exec(page.url())![1]!
    const run = await finishedRun(api.bodies, runId)

    const scenarios = [...(run.baseline ? [run.baseline] : []), ...(run.candidates ?? [])]
    const recommended = scenarios.find((s) => s.scenario_id === run.recommendation?.scenario_id)
    expect(recommended, 'the run has a recommended feasible plan').toBeTruthy()
    expect(recommended!.feasible).toBe(true)

    await expect(page.getByRole('link', { name: /Next: What it affects/ })).toBeVisible({ timeout: 30_000 })

    // Step 3: Quick fix vs TRACE, numbers exactly as the API returned them.
    await page.goto(`/guided/${runId}/fixes`)
    const compare = page.getByTestId('compare-futures')
    await expect(compare).toBeVisible({ timeout: 30_000 })
    await expect(page.getByTestId('compare-trace-cost')).toHaveText(eur.format(recommended!.metrics.objective_eur))
    const greedy = scenarios.find(
      (s) => s.source === 'GREEDY' && s.feasible && s.scenario_id !== recommended!.scenario_id,
    )
    if (greedy) await expect(page.getByTestId('compare-quick-cost')).toHaveText(eur.format(greedy.metrics.objective_eur))
    for (const badge of await compare.getByTestId('origin-badge').all()) await expect(badge).toHaveText(/Engine/i)

    // Expert view: graph and replay on the same run.
    await page.goto(`/workspace/${runId}`)
    await expect(page.getByTestId('chain-summary').first()).toBeVisible({ timeout: 30_000 })
    await expect(page.locator('[data-testid^="graph-node-"]').first()).toBeVisible()
    await page.getByTestId('play-day').click()
    await expect(page.getByTestId('play-day')).toHaveText(/Pause/)

    await api.assertNoFallback()
  })

  test('the guard fails when a result falls back to fixtures', async ({ page }) => {
    // Rewrite every engine result the browser receives into a FIXTURE one: the guard must catch it.
    await page.route('**/api/runs/**', async (route) => {
      const res = await route.fetch()
      const text = (await res.text()).replaceAll('"origin":"ENGINE"', '"origin":"FIXTURE"')
      await route.fulfill({ response: res, body: text })
    })
    await signInWithPracticeAccount(page)
    const api = watchApi(page)
    // The demo numbers live on the demo's result slide (Aya 1's redesign; formerly on Home).
    await page.goto('/demo')
    await page.getByRole('button', { name: /Slide 4: The result/ }).click()
    await expect(page.getByText(/illustrative values|Computed by the simulation engine/i)).toBeVisible({
      timeout: 60_000,
    })
    await expect(api.assertNoFallback()).rejects.toThrow(/FIXTURE/)
  })
})
