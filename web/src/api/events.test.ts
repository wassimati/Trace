import { describe, expect, it } from 'vitest'
import { lastSeq, mergeEvents } from './events'
import type { RunEvent } from './types'

const ev = (seq: number, run_id = 'run-0001', summary = `event ${seq}`): RunEvent => ({
  seq,
  run_id,
  stage: 'EVALUATING',
  type: 'PLAN_EVALUATED',
  summary,
  refs: [],
  at: '2026-12-04T10:00:00Z',
})

describe('mergeEvents', () => {
  it('drops duplicates on (run_id, seq) and keeps the first copy', () => {
    const merged = mergeEvents([ev(1), ev(2)], [ev(2, 'run-0001', 'replayed'), ev(3)])
    expect(merged.map((e) => e.seq)).toEqual([1, 2, 3])
    expect(merged[1]?.summary).toBe('event 2')
  })

  it('sorts out-of-order pages by seq', () => {
    expect(mergeEvents([ev(3)], [ev(1), ev(2)]).map((e) => e.seq)).toEqual([1, 2, 3])
  })

  it('keeps the same seq from different runs apart', () => {
    expect(mergeEvents([ev(1, 'run-a')], [ev(1, 'run-b')])).toHaveLength(2)
  })

  it('computes the next after_seq', () => {
    expect(lastSeq([])).toBe(0)
    expect(lastSeq([ev(4), ev(9), ev(2)])).toBe(9)
  })
})
