/**
 * Incremental parser for a `text/event-stream` body (WHATWG SSE framing). The run event stream
 * sends `id: <seq>`, `event: <type>`, `data: <RunEvent JSON>` and heartbeat comments
 * (docs/api-contracts.md, "Run events"). Chunks may split lines anywhere.
 */
export interface SseMessage {
  id?: string
  event?: string
  data: string
}

export class SseParser {
  private buffer = ''
  private data: string[] = []
  private id: string | undefined
  private event: string | undefined

  /** Feeds a decoded chunk; returns the messages it completed. */
  feed(chunk: string): SseMessage[] {
    this.buffer += chunk
    const out: SseMessage[] = []
    // A trailing "\r" may be the first half of "\r\n": keep it until the next chunk.
    const lines = this.buffer.split(/\r\n|\r(?!$)|\n/)
    this.buffer = lines.pop() ?? ''
    for (const line of lines) {
      const message = this.line(line)
      if (message) out.push(message)
    }
    return out
  }

  private line(line: string): SseMessage | undefined {
    if (line === '') return this.dispatch()
    if (line.startsWith(':')) return undefined // comment / heartbeat
    const colon = line.indexOf(':')
    const field = colon === -1 ? line : line.slice(0, colon)
    let value = colon === -1 ? '' : line.slice(colon + 1)
    if (value.startsWith(' ')) value = value.slice(1)
    if (field === 'data') this.data.push(value)
    else if (field === 'id') this.id = value
    else if (field === 'event') this.event = value
    return undefined
  }

  private dispatch(): SseMessage | undefined {
    const message = this.data.length ? { id: this.id, event: this.event, data: this.data.join('\n') } : undefined
    this.data = []
    this.event = undefined
    return message
  }
}
