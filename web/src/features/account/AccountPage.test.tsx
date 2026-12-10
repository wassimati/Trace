import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { routes } from '@/app/router'
import { PERMISSIONS, ROLE_PRESETS } from './roles'

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return router
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const error = (status: number, code: string, message: string, details = {}) =>
  json({ error: { code, message, details } }, status)

const ME = '11111111-1111-4111-8111-111111111111'
const OTHER = '22222222-2222-4222-8222-222222222222'
const ORG = '33333333-3333-4333-8333-333333333333'
const ALL = PERMISSIONS.map((p) => p.id)
const PLANNER = ROLE_PRESETS.find((r) => r.name === 'Planner')!.permissions

/** A hand-written fake of the v2 identity API (test data, not real users). */
function fakeServer(opts: { signedIn?: boolean; myPermissions?: readonly string[] } = {}) {
  let signedIn = opts.signedIn ?? true
  const myPermissions = [...(opts.myPermissions ?? ALL)]
  const orgs = [{ org_id: ORG, name: 'Test Freight', created_at: '2026-12-05T08:00:00Z' }]
  const members = [
    { membership_id: 'm1', org_id: ORG, user_id: ME, permissions: myPermissions, site_ids: null, approval_limit: null },
    {
      membership_id: 'm2',
      org_id: ORG,
      user_id: OTHER,
      permissions: [...PLANNER],
      site_ids: ['HUB-N'],
      approval_limit: { amount_minor: 50_000, currency: 'EUR' },
    },
  ]
  const fetch = vi.fn(async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? 'GET'
    if (url === '/api/health') return json({ status: 'ok' })
    if (!signedIn && url !== '/api/v2/auth/logout') return error(401, 'UNAUTHORIZED', 'no session')
    if (url === '/api/v2/me')
      return json({ user_id: ME, display_name: 'Test Dispatcher', memberships: members.slice(0, 1) })
    if (url === '/api/v2/orgs' && method === 'GET') return json({ items: orgs, next_cursor: null })
    if (url === '/api/v2/orgs' && method === 'POST') {
      const org = { org_id: 'new-org', name: JSON.parse(init.body as string).name, created_at: '2026-12-05T09:00:00Z' }
      orgs.unshift(org)
      return json(org, 201)
    }
    if (url === '/api/v2/auth/logout') {
      signedIn = false
      return new Response(null, { status: 204 })
    }
    if (url === `/api/v2/orgs/${ORG}/memberships`) {
      if (!myPermissions.includes('member:admin')) return error(403, 'FORBIDDEN', 'missing permission member:admin')
      return json({ items: members, next_cursor: null })
    }
    if (url.startsWith(`/api/v2/orgs/${ORG}/memberships/`) && method === 'PUT') {
      const body = JSON.parse(init.body as string)
      const extra = body.permissions.filter((p: string) => !myPermissions.includes(p))
      if (extra.length) return error(403, 'FORBIDDEN', 'you cannot grant permissions you do not hold', { permissions: extra })
      return json({ membership_id: 'm3', org_id: ORG, ...body })
    }
    throw new Error(`unexpected ${method} ${url}`)
  })
  return fetch
}

beforeEach(() => {
  sessionStorage.clear()
  vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
})
afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('Your team page (TEN-01, TEN-03)', () => {
  it('offers the company sign-in when the server says there is no session', async () => {
    vi.stubGlobal('fetch', fakeServer({ signedIn: false }))
    const router = renderAt('/account')
    expect(await screen.findByRole('link', { name: /Sign in with your company account/ })).toHaveAttribute(
      'href',
      '/api/v2/auth/login',
    )
    expect(router.state.location.pathname).toBe('/signin')
  })

  it('says plainly when real accounts are not switched on, and offers practice', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => error(503, 'DISABLED', 'login is not configured in this deployment (TRACE_OIDC_*)')),
    )
    renderAt('/signin')
    expect(await screen.findByText(/Company accounts are not switched on here yet/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Sign in as Dana Dispatcher/ })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /company account/ })).not.toBeInTheDocument()
  })

  it('in mock mode shows no made-up account and calls no server', async () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'mock')
    const fetch = vi.fn().mockRejectedValue(new Error('must not be called'))
    vi.stubGlobal('fetch', fetch)
    renderAt('/account')
    expect(await screen.findByText(/Company accounts are not switched on here yet/)).toBeInTheDocument()
    expect(screen.queryByText(/Signed in as/)).not.toBeInTheDocument()
    expect(fetch.mock.calls.filter(([u]) => String(u).startsWith('/api/v2'))).toHaveLength(0)
  })

  it('shows who is signed in, their user ID, organizations and role', async () => {
    vi.stubGlobal('fetch', fakeServer())
    renderAt('/account')
    expect(await screen.findByRole('heading', { name: /Signed in as Test Dispatcher/ })).toBeInTheDocument()
    expect(screen.getByTestId('my-user-id')).toHaveTextContent(ME)
    const orgs = screen.getByRole('region', { name: 'Your organizations' })
    expect(await within(orgs).findByText('Test Freight')).toBeInTheDocument()
    expect(within(orgs).getByText('Your role: Admin')).toBeInTheDocument()
    expect(within(orgs).getByRole('link', { name: 'Manage members' })).toHaveAttribute('href', `/account/orgs/${ORG}`)
  })

  it('creates an organization with the CSRF header', async () => {
    const fetch = fakeServer()
    vi.stubGlobal('fetch', fetch)
    renderAt('/account')
    await userEvent.type(await screen.findByLabelText('New organization'), 'Second Hub Ltd')
    await userEvent.click(screen.getByRole('button', { name: 'Create organization' }))
    expect(await screen.findByText('Created "Second Hub Ltd". You are its admin.')).toBeInTheDocument()
    const post = fetch.mock.calls.find(([u, i]) => u === '/api/v2/orgs' && i?.method === 'POST')
    expect(post?.[1]?.headers).toMatchObject({ 'X-TRACE-CSRF': '1' })
  })

  it('signs out and comes back to the welcome page', async () => {
    vi.stubGlobal('fetch', fakeServer())
    renderAt('/account')
    await userEvent.click(await screen.findByRole('button', { name: 'Sign out' }))
    expect(await screen.findByRole('heading', { name: /When a delivery truck breaks down/ })).toBeInTheDocument()
  })
})

describe('Members page (TEN-03)', () => {
  it('lists members with role, sites and approval limit, and never lets you edit yourself', async () => {
    vi.stubGlobal('fetch', fakeServer())
    renderAt(`/account/orgs/${ORG}`)
    expect(await screen.findByRole('heading', { name: 'Members of Test Freight' })).toBeInTheDocument()
    const table = screen.getByRole('table')
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(2)
    expect(within(rows[0]!).getByText('(you)')).toBeInTheDocument()
    expect(within(rows[0]!).getByText('You cannot change yourself')).toBeInTheDocument()
    expect(within(rows[1]!).getByText('Planner')).toBeInTheDocument()
    expect(within(rows[1]!).getByText('HUB-N')).toBeInTheDocument()
    expect(within(rows[1]!).getByText('€500.00')).toBeInTheDocument()
  })

  it('adds a member from a role preset with sites and a limit', async () => {
    const fetch = fakeServer()
    vi.stubGlobal('fetch', fetch)
    renderAt(`/account/orgs/${ORG}`)
    await userEvent.type(await screen.findByLabelText('User ID'), OTHER)
    await userEvent.click(screen.getByRole('button', { name: /Approver/ }))
    await userEvent.type(screen.getByLabelText('Sites'), 'HUB-N, HUB-S')
    await userEvent.type(screen.getByLabelText('Can approve plans up to (€)'), '250')
    await userEvent.click(screen.getByRole('button', { name: 'Save member' }))
    expect(await screen.findByText('Saved. This person is now: Approver.')).toBeInTheDocument()
    const put = fetch.mock.calls.find(([, i]) => i?.method === 'PUT')!
    expect(put[0]).toBe(`/api/v2/orgs/${ORG}/memberships/${OTHER}`)
    expect(JSON.parse(put[1]!.body as string)).toMatchObject({
      user_id: OTHER,
      site_ids: ['HUB-N', 'HUB-S'],
      approval_limit: { amount_minor: 25_000, currency: 'EUR' },
    })
  })

  it('greys out roles and permissions you cannot give', async () => {
    const mine = [...PLANNER, 'member:admin']
    vi.stubGlobal('fetch', fakeServer({ myPermissions: mine }))
    renderAt(`/account/orgs/${ORG}`)
    expect(await screen.findByRole('button', { name: /^Admin/ })).toBeDisabled()
    expect(screen.getByRole('button', { name: /^Approver/ })).toBeDisabled()
    expect(screen.getByRole('button', { name: /^Planner/ })).toBeEnabled()
    expect(screen.getByRole('checkbox', { name: 'Approve a plan' })).toBeDisabled()
  })

  it('explains when you may not manage members', async () => {
    vi.stubGlobal('fetch', fakeServer({ myPermissions: ['org:read'] }))
    renderAt(`/account/orgs/${ORG}`)
    expect(await screen.findByText('Only members who can "Manage members" see this list.')).toBeInTheDocument()
  })
})

describe('Practice with sample data (TEN-01)', () => {
  it('signs in, creates the team and adds a sample person with everything filled in, never calling the server', async () => {
    const fetch = vi.fn(async (url: string) =>
      url === '/api/health'
        ? json({ status: 'ok' })
        : error(503, 'DISABLED', 'login is not configured in this deployment (TRACE_OIDC_*)'),
    )
    vi.stubGlobal('fetch', fetch)
    renderAt('/account') // signed out: sent to sign in, and back here afterwards

    // Sign in: one button per sample person and role
    expect(await screen.findByRole('button', { name: /Sign in as Dana Dispatcher\s*Admin/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Sign in as Lea Viewer\s*Viewer/ })).toHaveTextContent('change nothing')
    // Sign up: already filled in
    await userEvent.click(screen.getByRole('tab', { name: 'Sign up' }))
    expect(screen.getByLabelText('Your name')).toHaveValue('Dana Dispatcher')
    expect(screen.getByLabelText('Email')).toHaveValue('dana@semicolon.example')
    expect(screen.getByLabelText('Password')).not.toHaveValue('')
    const calls = fetch.mock.calls.length
    await userEvent.click(screen.getByRole('button', { name: 'Sign up' }))

    // Your team: practice banner, team name filled in
    expect(await screen.findByRole('heading', { name: /Signed in as Dana Dispatcher/ })).toBeInTheDocument()
    expect(screen.getByText('Practice with sample data.')).toBeInTheDocument()
    expect(screen.getByLabelText('New organization')).toHaveValue('Semicolon Logistics')
    await userEvent.click(screen.getByRole('button', { name: 'Create organization' }))
    expect(await screen.findByText('Your role: Admin')).toBeInTheDocument()

    // Members: a sample person, role, sites and limit filled in
    await userEvent.click(screen.getByRole('link', { name: 'Manage members' }))
    expect(await screen.findByRole('heading', { name: 'Members of Semicolon Logistics' })).toBeInTheDocument()
    expect(screen.getByLabelText('Person')).toHaveDisplayValue('Omar Approver (sample person)')
    expect(screen.getByRole('button', { name: /^Approver/ })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByLabelText('Can approve plans up to (€)')).toHaveValue('500')
    await userEvent.click(screen.getByRole('button', { name: 'Save member' }))
    expect(await screen.findByText('Saved. Omar Approver is now: Approver.')).toBeInTheDocument()
    expect(within(screen.getByRole('table')).getByText('Omar Approver')).toBeInTheDocument()
    // The next sample person is ready
    expect(screen.getByLabelText('Person')).toHaveDisplayValue('Sam Planner (sample person)')

    expect(fetch.mock.calls.slice(calls).filter(([u]) => String(u).startsWith('/api/v2'))).toHaveLength(0)
  })

  it('the admin adds Sam for North Hub only; signed in as Sam, the app says so and hides admin actions', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => error(503, 'DISABLED', 'off')))
    renderAt('/account')
    await userEvent.click(await screen.findByRole('button', { name: /Sign in as Dana Dispatcher/ }))
    await userEvent.click(await screen.findByRole('button', { name: 'Create organization' }))
    await userEvent.click(await screen.findByRole('link', { name: 'Manage members' }))
    await userEvent.selectOptions(await screen.findByLabelText('Person'), 'Sam Planner (sample person)')
    expect(screen.getByLabelText('Sites')).toHaveValue('HUB-N')
    await userEvent.click(screen.getByRole('button', { name: 'Save member' }))
    expect(await screen.findByText('Saved. Sam Planner is now: Planner.')).toBeInTheDocument()

    // Switch to Sam: the team made by Dana is still there
    await userEvent.click(screen.getByRole('link', { name: 'Back to your team' }))
    await userEvent.click((await screen.findAllByRole('link', { name: 'Switch person' }))[0]!)
    await userEvent.click(await screen.findByRole('button', { name: /Sign in as Sam Planner/ }))
    expect(await screen.findByRole('heading', { name: /Signed in as Sam Planner/ })).toBeInTheDocument()
    expect(await screen.findByText(/Dana Dispatcher \(Admin\) added you to Semicolon Logistics/)).toBeInTheDocument()
    expect(screen.getByText(/as Planner: North Hub only/)).toBeInTheDocument()
    expect(screen.getByText('Your role: Planner')).toBeInTheDocument()
    expect(screen.getByText('Only admins manage members')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Create organization' })).not.toBeInTheDocument()
    expect(screen.getByText('Only an admin creates an organization.')).toBeInTheDocument()

    // Lea was not added: she is told to ask an admin
    await userEvent.click(screen.getAllByRole('link', { name: 'Switch person' })[0]!)
    await userEvent.click(await screen.findByRole('button', { name: /Sign in as Lea Viewer/ }))
    expect(await screen.findByText(/You are not in any team yet. Ask an admin to add you/)).toBeInTheDocument()
  })

  it('leaving practice goes back to the welcome page', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => error(503, 'DISABLED', 'off')))
    sessionStorage.setItem('trace.practice', JSON.stringify({ name: 'Dana Dispatcher', orgs: [], members: [] }))
    renderAt('/account')
    await userEvent.click(await screen.findByRole('button', { name: 'Leave practice' }))
    expect(await screen.findByRole('heading', { name: /When a delivery truck breaks down/ })).toBeInTheDocument()
  })
})
