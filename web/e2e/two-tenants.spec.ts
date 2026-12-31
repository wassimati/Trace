import { readFileSync } from 'node:fs'
import { expect, test, type APIRequestContext, type BrowserContext, type Page } from '@playwright/test'

/**
 * RES-06 UI (Aya 2): tenant B, signed in, opens every page of tenant A's organization in the
 * browser. Each of A's org calls must answer 404, nothing of A may appear on screen or in any
 * response B receives, and the same pages work for A (control).
 *
 * Runs only in the `tenancy` project (TRACE_E2E_TENANCY=1) against a dev stack with
 * TRACE_DEV_AUTH (never production): API + cpu/io workers on a throwaway database made by
 * `backend/tests/tenancy/e2e_stack.py`, which prints TRACE_E2E_USER_A / _B. Data is synthetic.
 */

const USER_A = process.env.TRACE_E2E_USER_A ?? ''
const USER_B = process.env.TRACE_E2E_USER_B ?? ''
const SECRET = `Tenant A secret ${Date.now()}`
const DOC = JSON.parse(readFileSync(new URL('../../backend/app/data/snapshots/demo_mini.v2.json', import.meta.url), 'utf8'))

const PAGES = ['', '/network', '/data', '/decisions', '/resilience']
const WRITE = { 'X-TRACE-CSRF': '1' }

async function signIn(context: BrowserContext, baseURL: string, user: string) {
  await context.addCookies([{ name: 'trace_session', value: `dev.${user}`, url: baseURL }])
}

async function until<T>(read: () => Promise<T>, done: (v: T) => boolean, what: string): Promise<T> {
  for (let i = 0; i < 120; i++) {
    const v = await read()
    if (done(v)) return v
    await new Promise((r) => setTimeout(r, 500))
  }
  throw new Error(`timed out waiting for ${what}`)
}

/** Tenant A builds its organization through the API: network import, snapshot, incident, scan. */
async function buildTenantA(api: APIRequestContext) {
  const org = await (await api.post('/api/v2/orgs', { data: { name: SECRET }, headers: WRITE })).json()
  const base = `/api/v2/orgs/${org.org_id}`
  const up = await api.post(`${base}/imports`, { data: { ...DOC, name: SECRET }, headers: WRITE })
  expect(up.status(), await up.text()).toBe(202)
  const imported = await up.json()
  await until(
    async () => (await (await api.get(`${base}/jobs/${imported.job.job_id}`)).json()).status,
    (s) => ['succeeded', 'failed'].includes(s),
    'the import',
  )
  const snaps = (await (await api.get(`${base}/snapshots`)).json()).items
  expect(snaps.length).toBeGreaterThan(0)
  const act = await api.post(`${base}/snapshots/${snaps[0].snapshot_uuid}/activate`, { headers: WRITE })
  expect(act.status(), await act.text()).toBe(200)
  const active = await act.json()
  const inc = await api.post(`${base}/incidents`, {
    headers: { ...WRITE, 'Idempotency-Key': `e2e-inc-${Date.now()}` },
    data: {
      kind: 'VEHICLE_BREAKDOWN',
      subject_id: 'T-07',
      snapshot_id: DOC.snapshot_id,
      at_min: 500,
      expected_duration_min: 90,
      reported_at: '2026-12-05T08:20:00Z',
      proposed_by: 'HUMAN',
    },
  })
  expect(inc.status(), await inc.text()).toBe(201)
  const scan = await api.post(`${base}/analyses`, {
    headers: WRITE,
    data: { kind: 'n1_scan', snapshot_hash: active.content_hash, idempotency_key: `e2e-n1-${Date.now()}` },
  })
  expect(scan.status(), await scan.text()).toBe(202)
  const analysis = await scan.json()
  await until(
    async () => (await (await api.get(`${base}/analyses/${analysis.analysis_id}`)).json()).job.status,
    (s) => ['succeeded', 'failed'].includes(s),
    'the N-1 scan',
  )
  return {
    orgId: org.org_id as string,
    markers: [SECRET, (await inc.json()).incident_uuid, imported.import_id, active.content_hash] as string[],
  }
}

interface Seen {
  url: string
  status: number
  body: string
}

/** Records every /api response the page receives. */
function record(page: Page): Seen[] {
  const seen: Seen[] = []
  page.on('response', async (r) => {
    if (!r.url().includes('/api/')) return
    seen.push({ url: r.url(), status: r.status(), body: await r.text().catch(() => '') })
  })
  return seen
}

test.skip(!USER_A || !USER_B, 'needs TRACE_E2E_USER_A / TRACE_E2E_USER_B (backend/tests/tenancy/e2e_stack.py)')

test('tenant B never sees tenant A in the browser', async ({ browser, baseURL }) => {
  test.setTimeout(180_000)
  const ctxA = await browser.newContext()
  await signIn(ctxA, baseURL!, USER_A)
  const a = await buildTenantA(ctxA.request)

  // Control: A sees its own organization on its pages.
  const pageA = await ctxA.newPage()
  await pageA.goto('/account')
  await expect(pageA.getByText(SECRET).first()).toBeVisible()
  await pageA.goto(`/account/orgs/${a.orgId}/decisions`)
  await expect(pageA.getByText(SECRET).first()).toBeVisible()
  await pageA.goto(`/account/orgs/${a.orgId}/resilience`)
  await expect(pageA.getByRole('heading', { name: /Weak spots/ })).toBeVisible()
  await expect(pageA.getByTestId('weak-spot').first()).toBeVisible()

  // B: signed in with an organization of its own.
  const ctxB = await browser.newContext()
  await signIn(ctxB, baseURL!, USER_B)
  const own = await ctxB.request.post('/api/v2/orgs', { data: { name: 'Tenant B' }, headers: WRITE })
  expect(own.status()).toBe(201)
  const pageB = await ctxB.newPage()
  const seen = record(pageB)

  await pageB.goto('/account')
  await expect(pageB.getByText('Tenant B').first()).toBeVisible()
  for (const p of PAGES) {
    await pageB.goto(`/account/orgs/${a.orgId}${p}`)
    await pageB.waitForLoadState('networkidle')
    const text = await pageB.locator('body').innerText()
    for (const m of a.markers) expect(text, `page ${p || '/'} shows A's data`).not.toContain(m)
  }

  const toA = seen.filter((s) => s.url.includes(`/api/v2/orgs/${a.orgId}`))
  expect(toA.length, 'the pages must actually ask for A data').toBeGreaterThan(0)
  for (const s of toA) expect(s.status, `${s.url}`).toBe(404)
  for (const s of seen) {
    expect(s.status, `${s.url}`).toBeLessThan(500)
    for (const m of a.markers) expect(s.body, `${s.url} leaked A's data`).not.toContain(m)
  }
  await ctxA.close()
  await ctxB.close()
})
