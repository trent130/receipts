import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { claims, envelope, events, fakeInjection, matchState, overlays, profiles, recap, verdicts, verdictFor, claim } from './test/fixtures'
import { useMatchStore } from './store/matchStore'
import { hudCounters, latencyStats } from './lib/selectors'
import type { ClaimDetail } from './types/app'

vi.mock('./api/client', () => ({
  loadMatch: vi.fn(),
  replayState: vi.fn(),
  replayControl: vi.fn(),
  demoOperators: vi.fn(),
  subscribeStream: vi.fn(() => () => undefined),
  createProfile: vi.fn(),
  fetchOverlays: vi.fn(),
  fetchHud: vi.fn(),
  getJson: vi.fn(),
  claimDetail: vi.fn(),
  injectDemoClaim: vi.fn(),
  postJson: vi.fn(),
}))

import * as client from './api/client'
import { App } from './App'

const envelopes = overlays.map((overlay) => envelope(overlay))
const shownEver = envelopes.filter((item) => item.overlay.disposition !== 'dropped')
const hud = { counters: hudCounters(claims, verdicts, shownEver), latency: latencyStats(shownEver) }

const detail: ClaimDetail = {
  claim: claim('cl_0000001'),
  latest_verdict: verdictFor('cl_0000001'),
  verdict_history: [verdictFor('cl_0000001')],
  verifier_version: '0.1.0',
  recomputed_value: 0.31,
  verified: true,
  usable: true,
  lineage: [],
}

beforeEach(() => {
  useMatchStore.getState().reset()
  vi.mocked(client.loadMatch).mockResolvedValue({
    events,
    claims,
    verdicts,
    profiles,
    state: matchState,
    recap,
    overlays: envelopes,
    hud,
  })
  vi.mocked(client.replayState).mockResolvedValue({
    playing: false,
    speed: 1,
    position_ms: 21_000,
    duration_ms: 2_820_000,
  })
  vi.mocked(client.demoOperators).mockResolvedValue({ operators: [], speeds: [1, 5, 20, 60] })
  vi.mocked(client.subscribeStream).mockReturnValue(() => undefined)
  vi.mocked(client.createProfile).mockResolvedValue(profiles[1])
  vi.mocked(client.fetchOverlays).mockResolvedValue({
    match_id: 'ngt-ald-demo01',
    profile_id: profiles[1].profile_id,
    demo_mode: true,
    overlays: [envelope(overlays[4])],
  })
  vi.mocked(client.fetchHud).mockResolvedValue(hud)
  vi.mocked(client.getJson).mockResolvedValue(recap)
  vi.mocked(client.claimDetail).mockResolvedValue(detail)
  vi.mocked(client.injectDemoClaim).mockResolvedValue(fakeInjection())
})

describe('App', () => {
  it('loads the fixture match and renders the stage, scoreboard and HUD', async () => {
    render(<App />)
    expect(await screen.findByTestId('pitch')).toBeInTheDocument()
    expect(screen.getByTestId('scoreboard')).toHaveTextContent('1st half')
    expect(screen.getByTestId('clock')).toHaveTextContent('00:21')
    expect(screen.getByTestId('transparency-hud')).toBeInTheDocument()
    expect(screen.getByTestId('unverified-shown')).toHaveTextContent('0')
    expect(screen.getByTestId('latency-hud')).toBeInTheDocument()
    expect(screen.getByTestId('recap-view')).toBeInTheDocument()
    expect(client.loadMatch).toHaveBeenCalledWith('ngt-ald-demo01', 'prof_analyst_en', true)
  })

  it('opens the evidence panel from a chip', async () => {
    render(<App />)
    await screen.findByTestId('pitch')
    await userEvent.click(within(screen.getByTestId('overlay-layer')).getByTestId('evidence-chip'))
    expect(await screen.findByTestId('claim-panel')).toBeInTheDocument()
    expect(client.claimDetail).toHaveBeenCalledWith('ngt-ald-demo01', 'cl_0000001')
  })

  it('switches profile without restarting the match and resubscribes the overlay stream', async () => {
    const created = { ...profiles[1], profile_id: 'prof_analyst_sw' }
    vi.mocked(client.createProfile).mockResolvedValueOnce(created)
    render(<App />)
    await screen.findByTestId('pitch')
    vi.mocked(client.subscribeStream).mockClear()
    await userEvent.selectOptions(screen.getByLabelText('Language'), 'sw')
    await waitFor(() => expect(client.createProfile).toHaveBeenCalledWith(expect.objectContaining({ lang: 'sw' })))
    await waitFor(() =>
      expect(client.subscribeStream).toHaveBeenCalledWith(
        '/stream/overlays?profile_id=prof_analyst_sw',
        expect.anything(),
      ),
    )
    expect(client.fetchOverlays).toHaveBeenCalledWith('ngt-ald-demo01', 'prof_analyst_sw', true)
    expect(screen.getByTestId('current-profile')).toHaveTextContent('prof_analyst_sw')
    expect(screen.getByTestId('pitch')).toBeInTheDocument()
  })

  it('runs the demo injection flow and shows the verification loop', async () => {
    render(<App />)
    await screen.findByTestId('pitch')
    await userEvent.click(screen.getByRole('button', { name: 'Inject a bad claim' }))
    expect(await screen.findByTestId('injection-result')).toBeInTheDocument()
    expect(screen.getByTestId('injection-rejection')).toHaveTextContent('rejected')
    expect(screen.getByTestId('injection-verification')).toHaveTextContent('verified')
    expect(client.injectDemoClaim).toHaveBeenCalledWith({ claim_id: undefined, operator: undefined })
    // the injected (corrupted) rendering never reaches the overlay layer
    expect(within(screen.getByTestId('overlay-layer')).queryByText(/0\.36/)).not.toBeInTheDocument()
  })

  it('keeps the unverified-shown counter at zero in the HUD', async () => {
    render(<App />)
    await screen.findByTestId('pitch')
    expect(screen.getByTestId('unverified-shown')).toHaveAttribute('data-zero', 'true')
  })

  it('keeps the authoritative HUD after the overlays leave the screen', async () => {
    vi.mocked(client.replayState).mockResolvedValueOnce({
      playing: false,
      speed: 1,
      position_ms: 60_000,
      duration_ms: 2_820_000,
    })
    render(<App />)
    await screen.findByTestId('pitch')
    expect(screen.queryByTestId('overlay-ov_0000005')).not.toBeInTheDocument()
    expect(screen.getByTestId('claims-shown')).toHaveTextContent('2')
    expect(screen.getByTestId('overlays-shown')).toHaveTextContent('4')
    expect(screen.getByTestId('latency-p50')).not.toHaveTextContent('–')
    expect(screen.getByTestId('unverified-shown')).toHaveTextContent('0')
  })

  it('surfaces initial-bundle contract violations in the HUD', async () => {
    vi.mocked(client.loadMatch).mockResolvedValueOnce({
      events: [{ ...events[0], match_time_ms: -1 } as (typeof events)[number], ...events.slice(1)],
      claims,
      verdicts,
      profiles,
      state: matchState,
      recap,
      overlays: envelopes,
      hud,
    })
    render(<App />)
    expect(await screen.findByTestId('contract-violations')).toHaveTextContent('match_time_ms')
  })

  it('switches the recap between half time and full time', async () => {
    const fullTime = { ...recap, kind: 'full_time' as const, recap_id: 'rc_9000001' }
    vi.mocked(client.getJson).mockResolvedValueOnce(fullTime)
    render(<App />)
    await screen.findByTestId('pitch')
    await userEvent.click(screen.getByRole('tab', { name: 'Full-time' }))
    expect(await screen.findByRole('heading', { name: /full-time recap/i })).toBeInTheDocument()
    expect(client.getJson).toHaveBeenCalledWith(
      expect.stringContaining('kind=full_time'),
    )
  })

  it('refreshes the HUD when a later overlay arrives over SSE', async () => {
    render(<App />)
    await screen.findByTestId('pitch')
    expect(screen.getByTestId('claims-shown')).toHaveTextContent('2')
    const subscription = vi
      .mocked(client.subscribeStream)
      .mock.calls.find(([path]) => path.startsWith('/stream/overlays'))
    const handlers = subscription?.[1] as client.StreamHandlers
    const statCard = overlays.find((overlay) => overlay.overlay_id === 'ov_0000005')!
    const late = envelope({
      ...statCard,
      overlay_id: 'ov_9000009',
      source: { claim_ids: ['cl_0000003'] },
      payload: {
        metrics: [
          { ...(statCard as { payload: { metrics: object[] } }).payload.metrics[0], claim_id: 'cl_0000003' },
        ],
      },
    } as typeof statCard)
    act(() => handlers.onOverlay?.(late))
    await waitFor(() =>
      expect(screen.getByTestId('claims-shown')).toHaveTextContent('3'),
    )
  })

  it('keeps the last recap click when responses resolve out of order', async () => {
    const deferred = <T,>() => {
      let resolve!: (value: T) => void
      const promise = new Promise<T>((done) => (resolve = done))
      return { promise, resolve }
    }
    const fullTime = { ...recap, kind: 'full_time' as const, recap_id: 'rc_9000001' }
    const first = deferred<typeof recap>()
    const second = deferred<typeof recap>()
    vi.mocked(client.getJson).mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)
    render(<App />)
    await screen.findByTestId('pitch')
    await userEvent.click(screen.getByRole('tab', { name: 'Full-time' }))
    await userEvent.click(screen.getByRole('tab', { name: 'Half-time' }))
    await act(async () => {
      second.resolve(recap)
      await Promise.resolve()
    })
    await act(async () => {
      first.resolve(fullTime)
      await Promise.resolve()
    })
    expect(screen.getByRole('heading', { name: /half-time recap/i })).toBeInTheDocument()
  })

  it('serializes rapid replay actions while one is in flight', async () => {
    const replay = { playing: true, speed: 1, position_ms: 0, duration_ms: 2_820_000 }
    let resolve!: (value: typeof replay) => void
    const pending = new Promise<typeof replay>((done) => (resolve = done))
    vi.mocked(client.replayControl).mockReturnValueOnce(pending)
    render(<App />)
    await screen.findByTestId('pitch')
    await userEvent.click(screen.getByRole('button', { name: 'Play replay' }))
    await userEvent.click(screen.getByTestId('timeline-event-ev_0000006'))
    expect(client.replayControl).toHaveBeenCalledTimes(1)
    await act(async () => {
      resolve(replay)
      await Promise.resolve()
    })
  })

  it('toggles the theme', async () => {
    render(<App />)
    await screen.findByTestId('pitch')
    await userEvent.click(screen.getByRole('button', { name: 'Switch to light theme' }))
    expect(document.documentElement.dataset.theme).toBe('light')
    await userEvent.click(screen.getByRole('button', { name: 'Switch to dark theme' }))
    expect(document.documentElement.dataset.theme).toBe('dark')
  })

  it('shows an error banner when the API fails', async () => {
    vi.mocked(client.loadMatch).mockRejectedValueOnce(new Error('api is down'))
    render(<App />)
    expect(await screen.findByRole('alert')).toHaveTextContent('api is down')
  })

  it('shows an empty state when there is no match', async () => {
    vi.mocked(client.loadMatch).mockResolvedValueOnce({
      events: [],
      claims: [],
      verdicts: [],
      profiles,
      state: matchState,
      recap,
      overlays: [],
      hud: { counters: hudCounters([], [], []), latency: latencyStats([]) },
    })
    render(<App />)
    expect(await screen.findByText(/no match loaded/i)).toBeInTheDocument()
  })
})
