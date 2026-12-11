import { describe, expect, it, vi } from 'vitest'
import { envelope, events, overlay } from '../test/fixtures'
import {
  ApiError,
  getJson,
  injectDemoClaim,
  postJson,
  subscribeStream,
  type MessageEventLike,
  type MessageSource,
} from './client'

function response(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: status === 200 ? 'OK' : 'Not Found',
    json: async () => body,
  } as Response
}

describe('REST client', () => {
  it('returns parsed JSON', async () => {
    const fetchImpl = vi.fn(async () => response({ matches: [] }))
    await expect(getJson('/matches', fetchImpl)).resolves.toEqual({ matches: [] })
    expect(fetchImpl).toHaveBeenCalledWith('http://127.0.0.1:8000/matches', {})
  })

  it('throws an ApiError carrying the server detail', async () => {
    const fetchImpl = vi.fn(async () => response({ detail: 'unknown profile' }, 404))
    await expect(getJson('/profiles/nope', fetchImpl)).rejects.toMatchObject({
      name: 'ApiError',
      status: 404,
      message: 'unknown profile',
    })
  })

  it('posts JSON bodies', async () => {
    const fetchImpl = vi.fn(async (_input: string, _init?: RequestInit) => response({ status: 'rejected' }))
    await postJson('/demo/inject', { claim_id: 'cl_0000001' }, fetchImpl)
    const [, init] = fetchImpl.mock.calls[0]
    expect(init?.method).toBe('POST')
    expect(init?.body).toBe('{"claim_id":"cl_0000001"}')
  })
})

class FakeSource implements MessageSource {
  listeners = new Map<string, ((event: MessageEventLike) => void)[]>()
  closed = false
  onerror: ((event: unknown) => void) | null = null
  constructor(public url: string) {}
  addEventListener(type: string, listener: (event: MessageEventLike) => void): void {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener])
  }
  close(): void {
    this.closed = true
  }
  emit(type: string, data: unknown): void {
    for (const listener of this.listeners.get(type) ?? []) listener({ data: JSON.stringify(data) })
  }
  fail(): void {
    this.onerror?.({ type: 'error' })
  }
}

describe('subscribeStream', () => {
  function setup(path = '/stream/events') {
    const sources: FakeSource[] = []
    const scheduled: (() => void)[] = []
    const handlers = {
      onState: vi.fn(),
      onEvent: vi.fn(),
      onOverlay: vi.fn(),
      onClock: vi.fn(),
      onEnd: vi.fn(),
      onError: vi.fn(),
    }
    const close = subscribeStream(path, handlers, {
      apiBase: 'http://api',
      createSource: (url) => {
        const source = new FakeSource(url)
        sources.push(source)
        return source
      },
      schedule: (callback) => {
        scheduled.push(callback)
        return scheduled.length
      },
    })
    return { sources, scheduled, handlers, close }
  }

  it('dispatches every SSE event type', () => {
    const { sources, handlers } = setup()
    const source = sources[0]
    source.emit('state', { playing: false, speed: 1, position_ms: 0, duration_ms: 10 })
    source.emit('event', events[1])
    source.emit('overlay', envelope(overlay('ov_0000002')))
    source.emit('clock', { playing: true, speed: 5, position_ms: 100, duration_ms: 10, server_time: 'x' })
    expect(handlers.onState).toHaveBeenCalledOnce()
    expect(handlers.onEvent).toHaveBeenCalledWith(events[1])
    expect(handlers.onOverlay).toHaveBeenCalledOnce()
    expect(handlers.onClock).toHaveBeenCalledOnce()
  })

  it('resumes from the last event seq after a disconnect', () => {
    const { sources, scheduled, handlers } = setup()
    sources[0].emit('event', events[1])
    sources[0].fail()
    expect(handlers.onError).toHaveBeenCalledOnce()
    expect(scheduled).toHaveLength(1)
    scheduled[0]()
    expect(sources).toHaveLength(2)
    expect(sources[1].url).toContain('since_seq=2')
  })

  it('resumes overlays by start_ms', () => {
    const { sources, scheduled } = setup('/stream/overlays?profile_id=prof_analyst_en')
    sources[0].emit('overlay', envelope(overlay('ov_0000004')))
    sources[0].fail()
    scheduled[0]()
    expect(sources[1].url).toContain('since_ms=8200')
    expect(sources[1].url).toContain('profile_id=prof_analyst_en')
    expect(sources[1].url).toContain('&since_ms=')
  })

  it('stops after the end event and on close', () => {
    const { sources, scheduled, handlers } = setup()
    sources[0].emit('end', { reason: 'complete' })
    expect(handlers.onEnd).toHaveBeenCalledWith({ reason: 'complete' })
    expect(sources[0].closed).toBe(true)
    sources[0].fail()
    expect(scheduled).toHaveLength(0)
  })

  it('close prevents any reconnect', () => {
    const { sources, scheduled, close } = setup()
    close()
    expect(sources[0].closed).toBe(true)
    sources[0].fail()
    expect(scheduled).toHaveLength(0)
  })
})

describe('ApiError', () => {
  it('is an Error with a status', () => {
    const error = new ApiError(422, 'bad')
    expect(error).toBeInstanceOf(Error)
    expect(error.status).toBe(422)
  })
})

describe('injectDemoClaim', () => {
  it('posts to the demo endpoint', async () => {
    const fetchImpl = vi.fn(async (_input: string, _init?: RequestInit) => response({ operator: 'perturb_value' }))
    await injectDemoClaim({ claim_id: 'cl_0000001' }, fetchImpl)
    expect(fetchImpl.mock.calls[0][0]).toBe('http://127.0.0.1:8000/demo/inject')
  })
})
