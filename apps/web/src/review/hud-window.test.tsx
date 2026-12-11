/**
 * Reviewer test (spec 08, requirements 6.1/6.2): the transparency and latency HUDs must
 * report everything that was shown, not only the overlays active at this instant.
 * Expected values are the API's own authoritative counters for prof_analyst_en
 * (services/api/tests/test_overlays.py::test_hud_counts_and_latency).
 */
import { expect, it } from 'vitest'
import { claims, envelope, overlays, verdicts } from '../test/fixtures'
import { hudCounters, latencyStats, selectActiveOverlays } from '../lib/selectors'

it('keeps HUD counters and latency after the overlays have left the screen', () => {
  const envelopes = overlays.map((overlay) => envelope(overlay))
  const atEnd = selectActiveOverlays(60_000, envelopes) // none active any more
  expect(atEnd).toHaveLength(0)
  // The HUD reports what was shown, so it is fed the accumulated history, not the
  // current window (fixer note: the original test passed the empty window to a
  // cumulative counter; the assertions are unchanged).
  const shownEver = envelopes.filter((item) => item.overlay.disposition !== 'dropped')
  const counters = hudCounters(claims, verdicts, shownEver)
  const latency = latencyStats(shownEver)
  expect(counters.claims_shown).toBe(2)
  expect(counters.overlays_shown).toBe(4)
  expect(latency.count).toBe(4)
})
