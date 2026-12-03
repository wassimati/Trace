import { describe, expect, it } from 'vitest'
import { SseParser } from './sse'

describe('SseParser', () => {
  it('parses id, event and data frames as the run stream sends them', () => {
    const p = new SseParser()
    expect(p.feed('id: 1\nevent: RUN_STARTED\ndata: {"seq":1}\n\n')).toEqual([
      { id: '1', event: 'RUN_STARTED', data: '{"seq":1}' },
    ])
  })

  it('ignores heartbeat comments and joins multi-line data', () => {
    const p = new SseParser()
    expect(p.feed(': heartbeat\n\ndata: a\ndata: b\n\n')).toEqual([{ id: undefined, event: undefined, data: 'a\nb' }])
  })

  it('handles CRLF and chunks that split lines and line endings', () => {
    const p = new SseParser()
    const out = [...p.feed('id: 7\r'), ...p.feed('\nda'), ...p.feed('ta: {"seq"'), ...p.feed(':7}\r\n\r\n')]
    expect(out).toEqual([{ id: '7', event: undefined, data: '{"seq":7}' }])
  })

  it('keeps the last id across messages, as SSE does', () => {
    const p = new SseParser()
    expect(p.feed('id: 3\ndata: x\n\ndata: y\n\n').map((m) => m.id)).toEqual(['3', '3'])
  })
})
