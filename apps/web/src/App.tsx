/** The app shell: loads the fixture match, wires the streams and lays out the screen. */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import * as client from './api/client'
import { ClaimPanel } from './components/ClaimPanel'
import { DemoControls } from './components/DemoControls'
import { Huds } from './components/Huds'
import { OverlayLayer } from './components/OverlayLayer'
import { PitchCanvas, type RosterPlayer, type TeamInfo } from './components/PitchCanvas'
import { ProfileBar, type Preferences } from './components/ProfileBar'
import { RecapView, type RecapKind } from './components/RecapView'
import { ReplayControls } from './components/ReplayControls'
import { Scoreboard } from './components/Scoreboard'
import { Timeline } from './components/Timeline'
import { useMatchClock } from './hooks/useClock'
import { periodAt } from './lib/clock'
import {
  activePlayerTags,
  hudCounterBuckets,
  hudCounters,
  latencyStats,
  latestVerdicts,
  mergeHudCounters,
  selectActiveOverlays,
} from './lib/selectors'
import { framesFromEvents, positionsAt } from './lib/tracking'
import { validateDoc } from './lib/validation'
import { useMatchStore } from './store/matchStore'
import type { MatchEvent } from './types/contracts'
import type { ClaimDetail, DemoOperator, Injection } from './types/app'

export const MATCH_ID = (import.meta.env?.VITE_MATCH_ID as string | undefined) ?? 'ngt-ald-demo01'
export const DEMO_MODE = ((import.meta.env?.VITE_DEMO_MODE as string | undefined) ?? '1') !== '0'
const DEFAULT_PROFILE = 'prof_analyst_en'

function metadataOf(events: MatchEvent[]): { teams: TeamInfo[]; roster: RosterPlayer[] } {
  const first = events[0] as Extract<MatchEvent, { type: 'match_metadata' }> | undefined
  if (!first || first.type !== 'match_metadata') return { teams: [], roster: [] }
  const payload = first.payload
  return {
    teams: payload.teams as unknown as TeamInfo[],
    roster: payload.players as unknown as RosterPlayer[],
  }
}

export function App() {
  const store = useMatchStore()
  const [detail, setDetail] = useState<ClaimDetail | null>(null)
  const [highlightIds, setHighlightIds] = useState<string[]>([])
  const [operators, setOperators] = useState<DemoOperator[]>([])
  const [injection, setInjection] = useState<Injection | null>(null)
  const [busy, setBusy] = useState(false)
  const [theme, setTheme] = useState<'dark' | 'light'>('dark')
  const [recapKind, setRecapKind] = useState<RecapKind>('half_time')
  const overlayCleanup = useRef<(() => void) | null>(null)
  const recapRequest = useRef(0)
  const busyRef = useRef(false)
  const clockMs = useMatchClock(store.clock)

  const { teams, roster } = useMemo(() => metadataOf(store.events), [store.events])
  const claimsById = useMemo(() => new Map(store.claims.map((claim) => [claim.claim_id, claim])), [store.claims])
  const frames = useMemo(() => framesFromEvents(store.events), [store.events])
  const positions = useMemo(() => positionsAt(frames, clockMs), [frames, clockMs])
  const playerPositions = useMemo(
    () => new Map(positions.players.map((player) => [player.player_id, { x: player.x, y: player.y }])),
    [positions],
  )
  const active = useMemo(() => selectActiveOverlays(clockMs, store.overlays), [clockMs, store.overlays])
  // Cumulative, never windowed: an unverified overlay that was shown earlier must
  // still be counted after it expires. The API HUD is authoritative; the local
  // counters guard it and can only raise the unverified figure, never lower it.
  const receivedCounters = useMemo(
    () => hudCounters(store.claims, store.verdicts, store.overlays),
    [store.claims, store.verdicts, store.overlays],
  )
  const counters = useMemo(
    () => mergeHudCounters(store.hud?.counters ?? null, receivedCounters),
    [store.hud, receivedCounters],
  )
  const counterBuckets = useMemo(
    () => hudCounterBuckets(store.claims, store.verdicts, store.overlays),
    [store.claims, store.verdicts, store.overlays],
  )
  const latency = useMemo(
    () => store.hud?.latency ?? latencyStats(store.overlays, store.receivedAt),
    [store.hud, store.overlays, store.receivedAt],
  )
  const clientP50 = useMemo(
    () => latencyStats(store.overlays, store.receivedAt).client_p50_ms,
    [store.overlays, store.receivedAt],
  )
  const latest = useMemo(() => latestVerdicts(store.verdicts), [store.verdicts])
  const superseded = useMemo(() => new Set(store.claims.flatMap((claim) => (claim.supersedes ? [claim.supersedes] : []))), [store.claims])
  const demoCandidates = useMemo(
    () => store.claims.filter((claim) => latest.get(claim.claim_id)?.status === 'verified' && !superseded.has(claim.claim_id)),
    [store.claims, latest, superseded],
  )
  const currentProfile = store.profiles.find((profile) => profile.profile_id === store.currentProfileId) ?? null
  const period = useMemo(() => periodAt(store.events, clockMs), [store.events, clockMs])
  const eventLocations = useMemo(
    () =>
      new Map(
        store.events
          .filter((event) => 'location' in event && event.location)
          .map((event) => [event.event_id, (event as { location: { x: number; y: number } }).location]),
      ),
    [store.events],
  )
  const tagged = useMemo(() => activePlayerTags(active), [active])
  const taggedPlayerIds = tagged.map((tag) => tag.playerId)

  const ingestBundle = useCallback(
    (bundle: client.MatchBundle, profileId: string) => {
      const violations = [
        ...bundle.events.flatMap((event) => validateDoc('event', event)),
        ...bundle.claims.flatMap((claim) => validateDoc('claim', claim)),
        ...bundle.verdicts.flatMap((verdict) => validateDoc('verdict', verdict)),
        ...bundle.overlays.flatMap((item) => validateDoc('overlay', item.overlay)),
        ...validateDoc('matchstate', bundle.state),
        ...validateDoc('recap', bundle.recap),
        ...bundle.profiles.flatMap((profile) => validateDoc('profile', profile)),
      ]
      for (const violation of violations) store.recordViolation(violation)
      if (violations.length === 0) store.setBundle(bundle, MATCH_ID, DEMO_MODE, profileId)
      else store.setConnection('error', `refused ${violations.length} invalid document(s)`)
    },
    [store],
  )

  const subscribeOverlays = useCallback(
    (profileId: string) => {
      overlayCleanup.current?.()
      overlayCleanup.current = client.subscribeStream(`/stream/overlays?profile_id=${profileId}`, {
        onOverlay: (item) => {
          const violations = validateDoc('overlay', item.overlay)
          violations.forEach(store.recordViolation)
          if (violations.length === 0) store.ingestOverlay(item, Date.now())
        },
      })
    },
    [store],
  )

  // Initial load + SSE wiring.
  useEffect(() => {
    let cancelled = false
    const cleanups: (() => void)[] = []
    store.setConnection('loading')
    void (async () => {
      try {
        const bundle = await client.loadMatch(MATCH_ID, DEFAULT_PROFILE, DEMO_MODE)
        if (cancelled) return
        ingestBundle(bundle, DEFAULT_PROFILE)
        const replay = await client.replayState()
        if (cancelled) return
        store.setReplay(replay)
        store.setClock({
          position_ms: replay.position_ms,
          playing: replay.playing,
          speed: replay.speed,
          anchor: performance.now(),
        })
        const operatorsResponse = await client.demoOperators()
        if (cancelled) return
        setOperators(operatorsResponse.operators)

        const anchor = () => performance.now()
        cleanups.push(
          client.subscribeStream('/stream/state', {
            onState: (state) => store.setReplay(state),
            onClock: (clock) =>
              store.setClock({
                position_ms: clock.position_ms,
                playing: clock.playing,
                speed: clock.speed,
                server_time: clock.server_time,
                anchor: anchor(),
              }),
          }),
        )
        cleanups.push(
          client.subscribeStream('/stream/events', {
            onEvent: (event) => {
              const violations = validateDoc('event', event)
              violations.forEach(store.recordViolation)
              if (violations.length === 0) store.ingestEvent(event)
            },
            onClock: (clock) =>
              store.setClock({ position_ms: clock.position_ms, playing: clock.playing, speed: clock.speed, server_time: clock.server_time, anchor: anchor() }),
          }),
        )
        subscribeOverlays(DEFAULT_PROFILE)
      } catch (error) {
        if (cancelled) return
        store.setConnection('error', error instanceof Error ? error.message : String(error))
      }
    })()
    return () => {
      cancelled = true
      for (const cleanup of cleanups) cleanup()
      overlayCleanup.current?.()
    }
    // store actions are stable; run once.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    document.documentElement.dataset.theme = theme
  }, [theme])

  const replayAction = useCallback(
    async (action: 'play' | 'pause' | 'speed' | 'seek', options: { speed?: number; match_time_ms?: number } = {}) => {
      if (busyRef.current) return // serialize rapid seeks: the last click may not be the last response
      busyRef.current = true
      setBusy(true)
      try {
        const replay = await client.replayControl(action, options)
        store.setReplay(replay)
        store.setClock({
          position_ms: replay.position_ms,
          playing: replay.playing,
          speed: replay.speed,
          anchor: performance.now(),
        })
      } catch (error) {
        store.setConnection('error', error instanceof Error ? error.message : String(error))
      } finally {
        busyRef.current = false
        setBusy(false)
      }
    },
    [store],
  )

  const changeProfile = useCallback(
    async (preferences: Preferences) => {
      setBusy(true)
      try {
        const profile = await client.createProfile(preferences)
        store.upsertProfile(profile)
        store.setCurrentProfile(profile.profile_id)
        subscribeOverlays(profile.profile_id)
        const [overlays, hud] = await Promise.all([
          client.fetchOverlays(MATCH_ID, profile.profile_id, DEMO_MODE),
          client.fetchHud(MATCH_ID, profile.profile_id, DEMO_MODE),
        ])
        const violations = overlays.overlays.flatMap((item) => validateDoc('overlay', item.overlay))
        violations.forEach(store.recordViolation)
        if (violations.length === 0) store.setOverlays(overlays.overlays)
        store.setHud(hud)
        const recapRequestId = ++recapRequest.current
        try {
          const recap = await client.getJson<client.MatchBundle['recap']>(
            `/matches/${MATCH_ID}/recap?profile_id=${profile.profile_id}&demo=${DEMO_MODE}&kind=${recapKind}`,
          )
          if (recapRequestId === recapRequest.current) store.setRecap(recap)
        } catch {
          if (recapRequestId === recapRequest.current) store.setRecap(null)
        }
      } catch (error) {
        store.setConnection('error', error instanceof Error ? error.message : String(error))
      } finally {
        setBusy(false)
      }
    },
    [store, subscribeOverlays, recapKind],
  )

  const changeRecapKind = useCallback(
    async (kind: RecapKind) => {
      setRecapKind(kind)
      const request = ++recapRequest.current
      try {
        const recap = await client.getJson<client.MatchBundle['recap']>(
          `/matches/${MATCH_ID}/recap?profile_id=${store.currentProfileId ?? DEFAULT_PROFILE}&demo=${DEMO_MODE}&kind=${kind}`,
        )
        if (request === recapRequest.current) store.setRecap(recap)
      } catch {
        if (request === recapRequest.current) store.setRecap(null)
      }
    },
    [store],
  )

  const openEvidence = useCallback(
    async (claimIds: string[], eventIds: string[]) => {
      setHighlightIds(eventIds)
      const claimId = claimIds[0]
      if (!claimId) return
      try {
        const detail = await client.claimDetail(MATCH_ID, claimId)
        setDetail(detail)
      } catch (error) {
        store.setConnection('error', error instanceof Error ? error.message : String(error))
      }
    },
    [store],
  )

  const openClaim = useCallback(
    (claimId: string) => {
      const claim = claimsById.get(claimId)
      const eventIds =
        claim?.evidence.flatMap((evidence) =>
          evidence.kind === 'event' ? [evidence.event_id] : [],
        ) ?? []
      void openEvidence([claimId], eventIds)
    },
    [claimsById, openEvidence],
  )

  const inject = useCallback(
    async (payload: { claim_id?: string; operator?: string }) => {
      setBusy(true)
      try {
        setInjection(await client.injectDemoClaim(payload))
      } catch (error) {
        store.setConnection('error', error instanceof Error ? error.message : String(error))
      } finally {
        setBusy(false)
      }
    },
    [store],
  )

  const connectionLabel =
    store.connection === 'live' ? 'live' : store.connection === 'loading' ? 'connecting…' : store.connection

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark">R</span>
          <span className="brand-name">RECEIPTS</span>
          <span className="brand-sub">verified match intelligence</span>
        </div>
        <div className="topbar-right">
          <span className={`badge ${store.connection === 'live' ? 'ok' : store.connection === 'error' ? 'danger' : ''}`} data-testid="connection">
            {connectionLabel}
          </span>
          <button
            type="button"
            className="chip"
            onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
            aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
          >
            {theme === 'dark' ? '☀' : '☾'} theme
          </button>
        </div>
      </header>

      {store.error && (
        <div className="error-banner" role="alert">
          {store.error}
        </div>
      )}

      {store.connection === 'loading' && <p className="loading">Loading the fixture match…</p>}

      {store.events.length === 0 && store.violations.length > 0 && (
        <Huds
          counters={hudCounters([], [], [])}
          latency={latencyStats([])}
          violations={store.violations}
        />
      )}

      {store.events.length > 0 && (
        <>
          <Scoreboard
            teams={teams}
            score={store.matchState?.score ?? []}
            clockMs={clockMs}
            period={period}
            status={store.matchState?.status ?? 'live'}
          />
          <ProfileBar
            current={currentProfile}
            teams={teams}
            roster={roster}
            demoMode={store.demoMode}
            busy={busy}
            onChange={(preferences) => void changeProfile(preferences)}
          />
          <main className="layout">
            <section className="stage" aria-label="Replay stage">
              <div className="pitch-container">
                <PitchCanvas
                  frames={frames}
                  clockMs={clockMs}
                  teams={teams}
                  roster={roster}
                  highlightEventIds={highlightIds}
                  eventLocations={eventLocations}
                  focusPlayerIds={taggedPlayerIds}
                />
                <OverlayLayer
                  overlays={store.overlays}
                  clockMs={clockMs}
                  claims={claimsById}
                  teamNames={new Map(teams.map((team) => [team.team_id, team.short_name]))}
                  playerPositions={playerPositions}
                  demoMode={store.demoMode}
                  onChipClick={(claimIds, eventIds) => void openEvidence(claimIds, eventIds)}
                />
              </div>
              <Timeline
                events={store.events}
                durationMs={store.replay.duration_ms || store.events.at(-1)?.match_time_ms || 1}
                clockMs={clockMs}
                highlightEventIds={highlightIds}
                onSeek={(matchTimeMs) => void replayAction('seek', { match_time_ms: matchTimeMs })}
              />
              <ReplayControls
                replay={store.replay}
                clockMs={clockMs}
                busy={busy}
                onAction={(action, options) => void replayAction(action, options)}
              />
            </section>
            <aside className="side" aria-label="Evidence and controls">
              <Huds
                counters={counters}
                latency={latency}
                violations={store.violations}
                clientP50={clientP50}
                buckets={counterBuckets}
                onOpenClaim={openClaim}
              />
              <DemoControls
                demoMode={store.demoMode}
                candidates={demoCandidates}
                operators={operators}
                injection={injection}
                busy={busy}
                onInject={(payload) => void inject(payload)}
              />
              <RecapView
                recap={store.recap}
                claims={claimsById}
                selectedKind={recapKind}
                onSelectKind={(kind) => void changeRecapKind(kind)}
                onChipClick={(claimIds, eventIds) => void openEvidence(claimIds, eventIds)}
              />
            </aside>
          </main>
        </>
      )}

      {store.events.length === 0 && store.connection !== 'loading' && (
        <p className="empty-state">No match loaded. Start the API and reload.</p>
      )}

      <ClaimPanel
        detail={detail}
        onClose={() => {
          setDetail(null)
          setHighlightIds([])
        }}
      />
    </div>
  )
}
