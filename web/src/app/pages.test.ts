import { describe, expect, it } from 'vitest'
import { pages as eager } from './pages.eager'
import { pages as lazy } from './pages'
import { PAGE_NAMES } from './pageNames'

describe('page registry', () => {
  it('the lazy (browser) and eager (test) registries load the same component for every page', async () => {
    expect(Object.keys(lazy).sort()).toEqual([...PAGE_NAMES].sort())
    expect(Object.keys(eager).sort()).toEqual([...PAGE_NAMES].sort())
    for (const name of PAGE_NAMES) {
      const loaded = await (lazy[name].lazy as () => Promise<{ Component: unknown }>)()
      expect(loaded.Component, name).toBe(eager[name].Component)
    }
  })
})
