import { describe, expect, it } from 'vitest'
import { claims, claimsById, envelope, overlays, verdicts } from '../test/fixtures'
import type { OverlayEnvelope } from '../types/app'
import {
  activePlayerTags,
  claimsReviewed,
  describeAssertion,
  filterReviewed,
  formatMetricValue,
  hudCounterBuckets,
  hudCounters,
  latencyStats,
  latestVerdicts,
  mergeHudCounters,
  overlayClaimIds,
  overlayEnd,
  overlayEventIds,
  selectActiveOverlays,
} from './selectors'

const envelopes = overlays.map((overlay) => envelope(overlay))

describe('selectActiveOverlays', () => {
  it('renders only overlays active at the clock', () => {
    expect(selectActiveOverlays(7000, envelopes).map((item) => item.overlay.overlay_id)).toEqual(['ov_0000002'])
    expect(selectActiveOverlays(9000, envelopes).map((item) => item.overlay.overlay_id)).toEqual([
      'ov_0000002',
      'ov_0000004',
    ])
    expect(selectActiveOverlays(21_000, envelopes).map((item) => item.overlay.overlay_id)).toEqual([
      'ov_0000005',
      'ov_0000006',
    ])
  })

  it('never renders a dropped overlay, even inside its timing window', () => {
    const dropped = envelopes.filter((item) => item.overlay.disposition === 'dropped')
    expect(dropped.length).toBeGreaterThan(0)
    for (const item of dropped) {
      const active = selectActiveOverlays(item.overlay.timing.start_ms, envelopes)
      expect(active.map((entry) => entry.overlay.overlay_id)).not.toContain(item.overlay.overlay_id)
    }
  })

  it('respects slot capacity by priority', () => {
    const base = envelope(overlays.find((overlay) => overlay.overlay_id === 'ov_0000002')!)
    const low: OverlayEnvelope = { ...base, overlay: { ...base.overlay, overlay_id: 'ov_9000001', priority: 10 } }
    const high: OverlayEnvelope = { ...base, overlay: { ...base.overlay, overlay_id: 'ov_9000002', priority: 99 } }
    const active = selectActiveOverlays(7000, [low, high])
    expect(active.map((item) => item.overlay.overlay_id)).toEqual(['ov_9000002'])
  })

  it('ends a preempted overlay when its displacer starts', () => {
    const displacer = envelope(overlays.find((overlay) => overlay.overlay_id === 'ov_0000005')!)
    const preempted: OverlayEnvelope = {
      ...displacer,
      overlay: {
        ...displacer.overlay,
        overlay_id: 'ov_9000003',
        disposition: 'preempted',
        displaced_by: displacer.overlay.overlay_id,
      },
    }
    expect(overlayEnd(preempted, [preempted, displacer])).toBe(displacer.overlay.timing.start_ms)
    expect(selectActiveOverlays(displacer.overlay.timing.start_ms, [preempted, displacer]).map((i) => i.overlay.overlay_id)).not.toContain(
      'ov_9000003',
    )
  })
})

describe('filterReviewed', () => {
  const nonEnglish: OverlayEnvelope = {
    ...envelopes[0],
    overlay: { ...envelopes[0].overlay, lang: 'sw' },
    human_reviewed: false,
  }

  it('hides unreviewed non-English text in demo mode', () => {
    expect(filterReviewed([nonEnglish], true)).toHaveLength(0)
    expect(filterReviewed([nonEnglish], false)).toHaveLength(1)
  })

  it('keeps reviewed and English overlays in demo mode', () => {
    expect(filterReviewed([{ ...nonEnglish, human_reviewed: true }], true)).toHaveLength(1)
    expect(filterReviewed([{ ...nonEnglish, overlay: { ...nonEnglish.overlay, lang: 'en' } }], true)).toHaveLength(1)
  })
})

describe('claims and evidence', () => {
  it('collects claim ids from source and stat-card metrics', () => {
    expect(overlayClaimIds(overlays.find((overlay) => overlay.overlay_id === 'ov_0000002')!)).toEqual(['cl_0000005'])
    expect(overlayClaimIds(overlays.find((overlay) => overlay.overlay_id === 'ov_0000005')!)).toEqual(['cl_0000001'])
  })

  it('follows dependencies for event ids', () => {
    const causal = overlays.find((overlay) => overlay.overlay_id === 'ov_0000002')!
    // cl_0000005 depends on cl_0000002 (ev_0000006) and cl_0000003 (ev_0000007, ev_0000008)
    expect(overlayEventIds(causal, claimsById)).toEqual(['ev_0000006', 'ev_0000007', 'ev_0000008'])
  })

  it('tracks the latest verdict per claim', () => {
    const latest = latestVerdicts(verdicts)
    expect(latest.get('cl_0000005')?.status).toBe('verified')
    expect(latest.get('cl_0000004')?.status).toBe('rejected')
  })

  it('knows when every shown rendering is reviewed', () => {
    const reviewed = claimsReviewed(['cl_0000001'], claimsById, 'en')
    const unreviewedSw = claimsReviewed(['cl_0000001'], claimsById, 'sw')
    expect(reviewed).toBe(false) // the fixture marks even English as not reviewed
    expect(unreviewedSw).toBe(false)
    expect(claimsReviewed([], claimsById, 'sw')).toBe(true)
  })
})

describe('hudCounters', () => {
  it('counts the shown documents and keeps unverified shown at zero', () => {
    const shown = selectActiveOverlays(21_000, envelopes)
    const counters = hudCounters(claims, verdicts, shown)
    expect(counters.claims_verified).toBe(4)
    expect(counters.claims_rejected).toBe(1)
    expect(counters.claims_rewritten).toBe(1)
    expect(counters.claims_shown).toBe(1)
    expect(counters.overlays_shown).toBe(2)
    expect(counters.unverified_shown).toBe(0)
  })

  it('exposes a violation instead of hiding it', () => {
    const base = envelopes.find((item) => item.overlay.disposition === 'scheduled')!
    const forced = {
      ...base,
      overlay: { ...base.overlay, source: { claim_ids: ['cl_0000004'] } },
    } as OverlayEnvelope
    const counters = hudCounters(claims, verdicts, [forced])
    expect(counters.unverified_shown).toBe(1)
    expect(counters.unverified_shown_claim_ids).toEqual(['cl_0000004'])
  })

  it('counts everything ever shown, and ignores dropped documents', () => {
    const counters = hudCounters(claims, verdicts, envelopes)
    expect(counters.claims_shown).toBe(2)
    expect(counters.overlays_shown).toBe(4)
    expect(counters.unverified_shown).toBe(0)
  })

  it('groups the ids behind each counter for the drill-down', () => {
    const counters = hudCounters(claims, verdicts, envelopes)
    const buckets = hudCounterBuckets(claims, verdicts, envelopes)
    expect(buckets.verified).toHaveLength(counters.claims_verified)
    expect(buckets.rejected).toHaveLength(counters.claims_rejected)
    expect(buckets.rewritten).toHaveLength(counters.claims_rewritten)
    expect(buckets.shown).toHaveLength(counters.claims_shown)
    expect(buckets.overlays).toHaveLength(counters.overlays_shown)
    expect(buckets.unverified).toEqual(counters.unverified_shown_claim_ids)
  })

  it('lists an unverified shown claim in its bucket', () => {
    const base = envelopes.find((item) => item.overlay.disposition === 'scheduled')!
    const forced = {
      ...base,
      overlay: { ...base.overlay, source: { claim_ids: ['cl_0000004'] } },
    } as OverlayEnvelope
    expect(hudCounterBuckets(claims, verdicts, [forced]).unverified).toEqual(['cl_0000004'])
  })

  it('merges the authoritative HUD with overlays that arrived later', () => {
    const authoritative = hudCounters(claims, verdicts, envelopes)
    const local = {
      ...authoritative,
      claims_shown: authoritative.claims_shown + 1,
      overlays_shown: authoritative.overlays_shown + 1,
    }
    const merged = mergeHudCounters(authoritative, local)
    expect(merged.claims_shown).toBe(3)
    expect(merged.overlays_shown).toBe(5)
  })

  it('keeps the unverified count and its id list consistent when merging', () => {
    const authoritative = { ...hudCounters(claims, verdicts, []), unverified_shown: 1, unverified_shown_claim_ids: ['cl_A'] }
    const local = { ...authoritative, unverified_shown: 0, unverified_shown_claim_ids: ['cl_B', 'cl_A'] }
    const merged = mergeHudCounters(authoritative, local)
    expect(merged.unverified_shown_claim_ids).toEqual(['cl_A', 'cl_B'])
    expect(merged.unverified_shown).toBe(2)
  })

  it('uses the local counters when the API HUD has not arrived', () => {
    const local = hudCounters(claims, verdicts, envelopes)
    expect(mergeHudCounters(null, local)).toBe(local)
  })
})

describe('latencyStats', () => {
  const shown = envelopes.filter((item) => item.overlay.disposition !== 'dropped')

  it('computes nearest-rank percentiles and stage breakdown', () => {
    const stats = latencyStats(shown)
    expect(stats.count).toBe(4)
    expect(stats.p50_ms).toBe(430)
    expect(stats.p95_ms).toBe(950)
    expect(stats.last_ms).toBe(430)
    expect(stats.stages_p50_ms.verify).toBe(150)
  })

  it('includes the client receive time when known', () => {
    const first = shown.find((item) => item.overlay.latency)!
    const compiledAt = new Date(first.overlay.latency!.compiled_at).getTime()
    const stats = latencyStats([first], { [first.overlay.overlay_id]: compiledAt + 120 })
    expect(stats.client_p50_ms).toBe(120)
  })

  it('ignores implausible client deltas from historical fixture timestamps', () => {
    const first = shown.find((item) => item.overlay.latency)!
    const compiledAt = new Date(first.overlay.latency!.compiled_at).getTime()
    const skew = latencyStats([first], { [first.overlay.overlay_id]: compiledAt + 5_050_298_902 })
    expect(skew.client_p50_ms).toBeNull()
    const negative = latencyStats([first], { [first.overlay.overlay_id]: compiledAt - 5_000 })
    expect(negative.client_p50_ms).toBeNull()
  })

  it('rounds ranks half-up like the API', () => {
    const item = (n: number) =>
      ({
        overlay: {
          overlay_id: `ov_${n}`,
          latency: {
            event_emitted_at: '2026-10-14T09:00:00.000Z',
            compiled_at: `2026-10-14T09:00:00.${String(n * 100).padStart(3, '0')}Z`,
            stages_ms: { interpret: 1, explain: 1, verify: 1, render: 1 },
          },
        },
        human_reviewed: true,
        start_ms: n,
        end_ms: n + 1,
      }) as unknown as OverlayEnvelope
    const stats = latencyStats([1, 2, 3, 4, 5, 6].map(item))
    expect(stats.p50_ms).toBe(400)
    expect(stats.p95_ms).toBe(600)
  })
})

describe('text helpers', () => {
  it('describes every assertion kind without inventing numbers', () => {
    for (const claim of claims) {
      const text = describeAssertion(claim.assertion)
      expect(text.length).toBeGreaterThan(10)
      expect(text).not.toContain('undefined')
    }
  })

  it('formats metric values with their unit only', () => {
    expect(formatMetricValue(0.31, 'xg')).toBe('0.31 xG')
    expect(formatMetricValue(62.439, 'index')).toBe('62.44')
    expect(formatMetricValue(1, 'count')).toBe('1')
    expect(formatMetricValue(70.7317, 'pct')).toBe('70.73%')
  })

  it('reads the active player tags from shown overlays', () => {
    const shown = selectActiveOverlays(9000, envelopes)
    expect(activePlayerTags(shown)).toEqual([
      { overlayId: 'ov_0000004', playerId: 'p_205', indicator: { metric: 'speed_kmh', threshold: 10, observed: 12.4 } },
    ])
  })
})
