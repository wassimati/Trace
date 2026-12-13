import { describe, expect, it } from 'vitest'
import { qk } from './queryKeys'

describe('query keys', () => {
  it('scope every organization resource by org id under the v2 prefix', () => {
    const scoped = [
      qk.v2.snapshots('o'),
      qk.v2.network('o'),
      qk.v2.networkEntity('o', 'sites'),
      qk.v2.incidents('o'),
      qk.v2.decisions('o'),
      qk.v2.members('o'),
      qk.v2.vulnerabilities('o'),
      qk.v2.safetyEnvelope('o'),
      qk.v2.integrations('o'),
      qk.v2.fuel('o', 'FR'),
      qk.v2.analysis('o', 'a'),
      qk.v2.robustness('o', 'r'),
      qk.v2.whyNot('o', 'a', 'p'),
      qk.v2.attribution('o', 'a', 'p'),
      qk.v2.scenario('o', 'a', 's'),
    ]
    for (const k of scoped) {
      expect(k[0]).toBe('v2')
      expect(k[2]).toBe('o')
    }
    // an entity key is inside its resource key, so invalidating the resource refreshes it
    expect(qk.v2.networkEntity('o', 'sites').slice(0, 3)).toEqual([...qk.v2.network('o')])
    expect(qk.v2.snapshots('a')).not.toEqual(qk.v2.snapshots('b'))
  })
})
