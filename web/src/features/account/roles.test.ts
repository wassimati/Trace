import { describe, expect, it } from 'vitest'
import { PERMISSIONS, ROLE_PRESETS, roleName } from './roles'

describe('role presets (TEN-03)', () => {
  it('only use permissions from the closed set', () => {
    const known = new Set<string>(PERMISSIONS.map((p) => p.id))
    for (const role of ROLE_PRESETS) for (const p of role.permissions) expect(known.has(p)).toBe(true)
  })

  it('names exact matches and calls everything else Custom', () => {
    for (const role of ROLE_PRESETS) expect(roleName([...role.permissions].reverse())).toBe(role.name)
    expect(roleName(['org:read'])).toBe('Custom')
    expect(roleName([])).toBe('Custom')
  })

  it('Admin holds every permission, Viewer can change nothing', () => {
    expect(roleName(PERMISSIONS.map((p) => p.id))).toBe('Admin')
    const viewer = ROLE_PRESETS.find((r) => r.name === 'Viewer')!
    expect(viewer.permissions.every((p) => p.endsWith(':read'))).toBe(true)
  })
})
