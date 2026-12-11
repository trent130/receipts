/** Small Zustand store: the received documents plus replay/clock state. */
import { create } from 'zustand'
import type { Claim, MatchEvent, MatchState, Profile, Recap, Verdict } from '../types/contracts'
import type { HudCounters, Injection, LatencyStats, OverlayEnvelope, ReplayState } from '../types/app'
import type { ClockView } from '../lib/clock'

export type Connection = 'idle' | 'loading' | 'live' | 'error'

export interface HudSnapshot {
  counters: HudCounters
  latency: LatencyStats
}

export interface MatchBundleLike {
  events: MatchEvent[]
  claims: Claim[]
  verdicts: Verdict[]
  profiles: Profile[]
  state: MatchState
  recap: Recap
  overlays: OverlayEnvelope[]
  hud: HudSnapshot
}

interface MatchStore {
  matchId: string
  demoMode: boolean
  events: MatchEvent[]
  claims: Claim[]
  verdicts: Verdict[]
  profiles: Profile[]
  overlays: OverlayEnvelope[]
  matchState: MatchState | null
  recap: Recap | null
  hud: HudSnapshot | null
  currentProfileId: string | null
  replay: ReplayState
  clock: ClockView
  receivedAt: Record<string, number>
  violations: string[]
  injection: Injection | null
  connection: Connection
  error: string | null
  setBundle: (bundle: MatchBundleLike, matchId: string, demoMode: boolean, profileId: string) => void
  ingestEvent: (event: MatchEvent) => void
  ingestOverlay: (item: OverlayEnvelope, receivedAt: number) => void
  setOverlays: (overlays: OverlayEnvelope[]) => void
  setRecap: (recap: Recap | null) => void
  setClock: (clock: ClockView) => void
  setReplay: (replay: ReplayState) => void
  setProfiles: (profiles: Profile[]) => void
  upsertProfile: (profile: Profile) => void
  setCurrentProfile: (profileId: string) => void
  setHud: (hud: HudSnapshot) => void
  setInjection: (injection: Injection | null) => void
  recordViolation: (violation: string) => void
  setConnection: (connection: Connection, error?: string | null) => void
  reset: () => void
}

const initialReplay: ReplayState = { playing: false, speed: 1, position_ms: 0, duration_ms: 0 }
const initialClock: ClockView = { position_ms: 0, playing: false, speed: 1 }

export const useMatchStore = create<MatchStore>((set) => ({
  matchId: '',
  demoMode: true,
  events: [],
  claims: [],
  verdicts: [],
  profiles: [],
  overlays: [],
  matchState: null,
  recap: null,
  hud: null,
  currentProfileId: null,
  replay: initialReplay,
  clock: initialClock,
  receivedAt: {},
  violations: [],
  injection: null,
  connection: 'idle',
  error: null,

  setBundle: (bundle, matchId, demoMode, profileId) =>
    set({
      matchId,
      demoMode,
      events: bundle.events,
      claims: bundle.claims,
      verdicts: bundle.verdicts,
      profiles: bundle.profiles,
      overlays: bundle.overlays,
      matchState: bundle.state,
      recap: bundle.recap,
      hud: bundle.hud,
      currentProfileId: profileId,
      receivedAt: Object.fromEntries(
        bundle.overlays.map((item) => [item.overlay.overlay_id, Date.now()]),
      ),
      connection: 'live',
      error: null,
    }),
  ingestEvent: (event) =>
    set((state) =>
      state.events.some((existing) => existing.seq === event.seq)
        ? state
        : { events: [...state.events, event] },
    ),
  ingestOverlay: (item, receivedAt) =>
    set((state) => ({
      overlays: state.overlays.some((existing) => existing.overlay.overlay_id === item.overlay.overlay_id)
        ? state.overlays
        : [...state.overlays, item],
      receivedAt: { ...state.receivedAt, [item.overlay.overlay_id]: receivedAt },
    })),
  setOverlays: (overlays) => set({ overlays }),
  setRecap: (recap) => set({ recap }),
  setClock: (clock) => set({ clock }),
  setReplay: (replay) => set({ replay }),
  setProfiles: (profiles) => set({ profiles }),
  upsertProfile: (profile) =>
    set((state) => ({
      profiles: [
        ...state.profiles.filter((existing) => existing.profile_id !== profile.profile_id),
        profile,
      ],
    })),
  setCurrentProfile: (profileId) => set({ currentProfileId: profileId }),
  setHud: (hud) => set({ hud }),
  setInjection: (injection) => set({ injection }),
  recordViolation: (violation) =>
    set((state) =>
      state.violations.includes(violation)
        ? state
        : { violations: [violation, ...state.violations].slice(0, 20) },
    ),
  setConnection: (connection, error = null) => set({ connection, error }),
  reset: () =>
    set({
      matchId: '',
      demoMode: true,
      events: [],
      claims: [],
      verdicts: [],
      profiles: [],
      overlays: [],
      matchState: null,
      recap: null,
      hud: null,
      currentProfileId: null,
      replay: initialReplay,
      clock: initialClock,
      receivedAt: {},
      violations: [],
      injection: null,
      connection: 'idle',
      error: null,
    }),
}))
