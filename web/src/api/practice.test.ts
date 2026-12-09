import { beforeEach, describe, expect, it } from 'vitest'
import { ApiRequestError } from './client'
import { addedBy, practiceApi, practiceUserId, SAMPLE, startPractice, startPracticeAs } from './practice'

const [OMAR, SAM, LEA] = SAMPLE.people.map((p) => p.user_id) as [string, string, string]
const VIEWER = ['org:read', 'network:read', 'snapshot:read', 'analysis:read', 'decision:read']

function refused(fn: () => unknown, status: number) {
  try {
    fn()
  } catch (e) {
    expect(e).toBeInstanceOf(ApiRequestError)
    expect((e as ApiRequestError).status).toBe(status)
    return
  }
  throw new Error('expected a refusal')
}

beforeEach(() => sessionStorage.clear())

describe('practice: each person sees and does only what their role allows', () => {
  it('switching person keeps the team; the added person sees it and who added them', () => {
    startPractice('Dana Dispatcher')
    const org = practiceApi.createOrg('Semicolon Logistics')
    const view = practiceApi.putMember(org.org_id, {
      user_id: LEA,
      permissions: VIEWER,
      site_ids: ['HUB-N'],
      approval_limit: null,
    })
    startPracticeAs(LEA)
    expect(practiceUserId()).toBe(LEA)
    expect(practiceApi.me().display_name).toBe('Lea Viewer')
    expect(practiceApi.orgs().map((o) => o.name)).toEqual(['Semicolon Logistics'])
    expect(practiceApi.me().memberships[0]?.site_ids).toEqual(['HUB-N'])
    expect(addedBy(view.membership_id)).toBe(SAMPLE.me.user_id)
  })

  it('a viewer cannot edit the network, list members or create an organization', () => {
    startPractice('Dana Dispatcher')
    const org = practiceApi.createOrg('Semicolon Logistics')
    practiceApi.putMember(org.org_id, {
      user_id: LEA,
      permissions: VIEWER,
      site_ids: null,
      approval_limit: null,
    })
    startPracticeAs(LEA)
    expect(practiceApi.listNetwork(org.org_id, 'sites').length).toBeGreaterThan(0)
    refused(() => practiceApi.createNetwork(org.org_id, 'sites', 'X', { id: 'X' }), 403)
    refused(() => practiceApi.members(org.org_id), 403)
    refused(() => practiceApi.createOrg('Mine'), 403)
  })

  it('someone not added sees no organization, and its data answers 404', () => {
    startPractice('Dana Dispatcher')
    const org = practiceApi.createOrg('Semicolon Logistics')
    startPracticeAs(SAM)
    expect(practiceApi.orgs()).toEqual([])
    refused(() => practiceApi.listNetwork(org.org_id, 'sites'), 404)
  })

  it('an admin cannot give more than they have, nor change themselves', () => {
    startPractice('Dana Dispatcher')
    const org = practiceApi.createOrg('Semicolon Logistics')
    practiceApi.putMember(org.org_id, {
      user_id: OMAR,
      permissions: [...VIEWER, 'member:admin'],
      site_ids: null,
      approval_limit: null,
    })
    startPracticeAs(OMAR)
    refused(
      () =>
        practiceApi.putMember(org.org_id, {
          user_id: SAM,
          permissions: ['network:write'],
          site_ids: null,
          approval_limit: null,
        }),
      403,
    )
    refused(
      () =>
        practiceApi.putMember(org.org_id, {
          user_id: OMAR,
          permissions: VIEWER,
          site_ids: null,
          approval_limit: null,
        }),
      403,
    )
    expect(
      practiceApi.putMember(org.org_id, {
        user_id: SAM,
        permissions: VIEWER,
        site_ids: null,
        approval_limit: null,
      }).user_id,
    ).toBe(SAM)
  })
})
