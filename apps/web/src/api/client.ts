/** Typed REST + SSE client for the Receipts API. */
import type { Claim, MatchEvent, MatchState, Profile, Recap, Verdict } from '../types/contracts'
import type {
  ClaimDetail,
  DemoOperator,
  HudCounters,
  Injection,
  LatencyStats,
  MatchSummary,
  OverlayEnvelope,
  ReplayState,
} from '../types/app'

export const API_BASE: string =
  (import.meta.env?.VITE_API_BASE as string | undefined) ?? 'http://127.0.0.1:8000'

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

type FetchLike = (input: string, init?: RequestInit) => Promise<Response>

async function request<T>(path: string, init: RequestInit = {}, fetchImpl: FetchLike = fetch): Promise<T> {
  const response = await fetchImpl(`${API_BASE}${path}`, init)
  if (!response.ok) {
    let detail = response.statusText
    try {
      const body = (await response.json()) as { detail?: string }
      if (body.detail) detail = body.detail
    } catch {
      // keep the status text
    }
    throw new ApiError(response.status, detail)
  }
  return (await response.json()) as T
}

export function getJson<T>(path: string, fetchImpl?: FetchLike): Promise<T> {
  return request<T>(path, {}, fetchImpl)
}

export function postJson<T>(path: string, body: unknown, fetchImpl?: FetchLike): Promise<T> {
  return request<T>(
    path,
    { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) },
    fetchImpl,
  )
}

// ------------------------------------------------------------------ REST reads
export function listMatches(fetchImpl?: FetchLike): Promise<MatchSummary[]> {
  return getJson('/matches', fetchImpl)
}

export function listProfiles(fetchImpl?: FetchLike): Promise<{ profiles: Profile[] }> {
  return getJson('/profiles', fetchImpl)
}

export function createProfile(preferences: Partial<Profile>, fetchImpl?: FetchLike): Promise<Profile> {
  return postJson('/profiles', preferences, fetchImpl)
}

export interface OverlayResponse {
  match_id: string
  profile_id: string
  demo_mode: boolean
  overlays: OverlayEnvelope[]
}

export interface HudResponse {
  counters: HudCounters
  latency: LatencyStats
}

export function fetchOverlays(matchId: string, profileId: string, demoMode: boolean, fetchImpl?: FetchLike): Promise<OverlayResponse> {
  return getJson(`/matches/${matchId}/overlays?profile_id=${profileId}&demo=${demoMode}`, fetchImpl)
}

export function fetchHud(matchId: string, profileId: string, demoMode: boolean, fetchImpl?: FetchLike): Promise<HudResponse> {
  return getJson(`/matches/${matchId}/hud?profile_id=${profileId}&demo=${demoMode}`, fetchImpl)
}

export interface MatchBundle {
  events: MatchEvent[]
  claims: Claim[]
  verdicts: Verdict[]
  profiles: Profile[]
  state: MatchState
  recap: Recap
  overlays: OverlayEnvelope[]
  hud: HudResponse
}

export async function loadMatch(matchId: string, profileId: string, demoMode: boolean, fetchImpl?: FetchLike): Promise<MatchBundle> {
  const [events, claims, verdicts, profiles, state, recap, overlays, hud] = await Promise.all([
    getJson<{ events: MatchEvent[] }>(`/matches/${matchId}/events`, fetchImpl),
    getJson<{ claims: Claim[] }>(`/matches/${matchId}/claims`, fetchImpl),
    getJson<{ verdicts: Verdict[] }>(`/matches/${matchId}/verdicts`, fetchImpl),
    listProfiles(fetchImpl),
    getJson<MatchState>(`/matches/${matchId}/state`, fetchImpl),
    getJson<Recap>(`/matches/${matchId}/recap?profile_id=${profileId}&demo=${demoMode}`, fetchImpl),
    fetchOverlays(matchId, profileId, demoMode, fetchImpl),
    fetchHud(matchId, profileId, demoMode, fetchImpl),
  ])
  return {
    events: events.events,
    claims: claims.claims,
    verdicts: verdicts.verdicts,
    profiles: profiles.profiles,
    state,
    recap,
    overlays: overlays.overlays,
    hud,
  }
}

export function claimDetail(matchId: string, claimId: string, fetchImpl?: FetchLike): Promise<ClaimDetail> {
  return getJson(`/matches/${matchId}/claims/${claimId}`, fetchImpl)
}

export function replayState(fetchImpl?: FetchLike): Promise<ReplayState> {
  return getJson('/replay', fetchImpl)
}

export function replayControl(
  action: 'play' | 'pause' | 'speed' | 'seek',
  options: { speed?: number; match_time_ms?: number } = {},
  fetchImpl?: FetchLike,
): Promise<ReplayState> {
  return postJson('/replay', { action, ...options }, fetchImpl)
}

export function demoClaims(fetchImpl?: FetchLike): Promise<{ claims: Claim[] }> {
  return getJson('/demo/claims', fetchImpl)
}

export function demoOperators(fetchImpl?: FetchLike): Promise<{ operators: DemoOperator[]; speeds: number[] }> {
  return getJson('/demo/operators', fetchImpl)
}

export function injectDemoClaim(payload: { claim_id?: string; operator?: string }, fetchImpl?: FetchLike): Promise<Injection> {
  return postJson('/demo/inject', payload, fetchImpl)
}

// ---------------------------------------------------------------------- SSE
export interface MessageEventLike {
  data: string
}

export interface MessageSource {
  addEventListener(type: string, listener: (event: MessageEventLike) => void): void
  close(): void
  onerror: ((event: unknown) => void) | null
}

export type EventSourceFactory = (url: string) => MessageSource

export interface StreamHandlers {
  onState?: (state: ReplayState) => void
  onEvent?: (event: MatchEvent) => void
  onOverlay?: (overlay: OverlayEnvelope) => void
  onClock?: (clock: ReplayState & { server_time: string }) => void
  onEnd?: (payload: { reason: string }) => void
  onError?: (error: Error) => void
}

export interface StreamOptions {
  since?: number
  limit?: number
  tickMs?: number
  apiBase?: string
  createSource?: EventSourceFactory
  reconnectDelayMs?: number
  schedule?: (callback: () => void, delayMs: number) => unknown
}

const defaultSourceFactory: EventSourceFactory = (url) => new EventSource(url) as unknown as MessageSource

/**
 * Subscribe to one SSE endpoint and resume from the last delivered id after a
 * disconnect (EventSource's own reconnect cannot update the query string).
 */
export function subscribeStream(
  path: string,
  handlers: StreamHandlers,
  options: StreamOptions = {},
): () => void {
  const {
    apiBase = API_BASE,
    createSource = defaultSourceFactory,
    reconnectDelayMs = 1000,
    schedule = (callback, delayMs) => setTimeout(callback, delayMs),
  } = options
  const sinceParam = path.includes('overlays') ? 'since_ms' : 'since_seq'
  let since = options.since
  let closed = false
  let source: MessageSource | null = null
  let attempt = 0

  const connect = (): void => {
    if (closed) return
    const params = new URLSearchParams()
    if (since !== undefined) params.set(sinceParam, String(since))
    if (options.limit !== undefined) params.set('limit', String(options.limit))
    if (options.tickMs !== undefined) params.set('tick_ms', String(options.tickMs))
    const query = params.toString()
    const separator = path.includes('?') ? '&' : '?'
    source = createSource(`${apiBase}${path}${query ? separator + query : ''}`)

    source.addEventListener('state', (message) => handlers.onState?.(JSON.parse(message.data)))
    source.addEventListener('event', (message) => {
      const event = JSON.parse(message.data) as MatchEvent
      since = event.seq
      handlers.onEvent?.(event)
    })
    source.addEventListener('overlay', (message) => {
      const overlay = JSON.parse(message.data) as OverlayEnvelope
      since = overlay.start_ms
      handlers.onOverlay?.(overlay)
    })
    source.addEventListener('clock', (message) => handlers.onClock?.(JSON.parse(message.data)))
    source.addEventListener('end', (message) => {
      closed = true
      source?.close()
      handlers.onEnd?.(JSON.parse(message.data))
    })
    source.onerror = () => {
      if (closed) return
      source?.close()
      handlers.onError?.(new Error(`${path} disconnected`))
      attempt += 1
      const delay = Math.min(reconnectDelayMs * attempt, 10_000)
      schedule(() => {
        if (!closed) connect()
      }, delay)
    }
  }

  connect()
  return () => {
    closed = true
    source?.close()
  }
}
