/** Reviewer test (spec 08, requirement 8.2): violations from the initial bundle must reach the HUD. */
import { render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { events, matchState, recap, profiles } from '../test/fixtures'
import { useMatchStore } from '../store/matchStore'
import { hudCounters, latencyStats } from '../lib/selectors'

vi.mock('../api/client', () => ({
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

import * as client from '../api/client'
import { App } from '../App'

beforeEach(() => {
  useMatchStore.getState().reset()
  const badEvent = { ...events[0], match_time_ms: -1 }
  vi.mocked(client.loadMatch).mockResolvedValue({
    events: [badEvent, ...events.slice(1)],
    claims: [],
    verdicts: [],
    profiles,
    state: matchState,
    recap,
    overlays: [],
    hud: { counters: hudCounters([], [], []), latency: latencyStats([]) },
  })
  vi.mocked(client.replayState).mockResolvedValue({ playing: false, speed: 1, position_ms: 0, duration_ms: 1000 })
  vi.mocked(client.demoOperators).mockResolvedValue({ operators: [], speeds: [1] })
  vi.mocked(client.subscribeStream).mockReturnValue(() => undefined)
})

describe('requirement 8.2 violation surfacing', () => {
  it('shows the rejected document details in the HUD', async () => {
    render(<App />)
    expect(await screen.findByTestId('contract-violations')).toHaveTextContent('match_time_ms')
  })
})
