/** Pure selectors: everything on screen is a function of (clock, documents). */
import type { Claim, Overlay, Verdict } from '../types/contracts'
import type { HudBuckets, HudCounters, LatencyStats, OverlayEnvelope } from '../types/app'

export const SLOT_CAPACITY: Record<string, number> = {
  lower_third: 1,
  stat_card: 1,
  momentum_bar: 1,
  player_tag: 3,
}

export const SHOWN_DISPOSITIONS = new Set(['scheduled', 'preempted'])

/** Effective end of an overlay: a preempted one stops when its displacer starts. */
export function overlayEnd(item: OverlayEnvelope, all: OverlayEnvelope[]): number {
  const overlay = item.overlay
  let end = overlay.timing.start_ms + overlay.timing.duration_ms
  if (overlay.disposition === 'preempted' && overlay.displaced_by) {
    const displacer = all.find((candidate) => candidate.overlay.overlay_id === overlay.displaced_by)
    if (displacer) end = Math.min(end, displacer.overlay.timing.start_ms)
  }
  return end
}

/**
 * Exactly the overlays active at `clockMs`, honouring slot capacities.
 * Dropped overlays are never active, whatever their timing says.
 */
export function selectActiveOverlays(
  clockMs: number,
  items: OverlayEnvelope[],
  all: OverlayEnvelope[] = items,
): OverlayEnvelope[] {
  const active = items.filter((item) => {
    const overlay = item.overlay
    if (!SHOWN_DISPOSITIONS.has(overlay.disposition)) return false
    return overlay.timing.start_ms <= clockMs && clockMs < overlayEnd(item, all)
  })
  const selected: OverlayEnvelope[] = []
  for (const [kind, capacity] of Object.entries(SLOT_CAPACITY)) {
    const ofKind = active
      .filter((item) => item.overlay.kind === kind)
      .sort(
        (a, b) =>
          b.overlay.priority - a.overlay.priority ||
          a.overlay.timing.start_ms - b.overlay.timing.start_ms ||
          a.overlay.overlay_id.localeCompare(b.overlay.overlay_id),
      )
    selected.push(...ofKind.slice(0, capacity))
  }
  return selected.sort((a, b) => a.overlay.timing.start_ms - b.overlay.timing.start_ms)
}

export function overlayClaimIds(overlay: Overlay): string[] {
  const ids = [...((overlay.source as { claim_ids?: string[] } | undefined)?.claim_ids ?? [])]
  if (overlay.kind === 'stat_card') {
    for (const metric of overlay.payload.metrics) ids.push(metric.claim_id)
  }
  return [...new Set(ids)]
}

/** Demo mode never shows unreviewed non-English text; elsewhere it is shown with a marker. */
export function filterReviewed(items: OverlayEnvelope[], demoMode: boolean): OverlayEnvelope[] {
  if (!demoMode) return items
  return items.filter((item) => item.overlay.lang === 'en' || item.human_reviewed)
}

export function overlayEventIds(overlay: Overlay, claims: Map<string, Claim>): string[] {
  const ids = new Set<string>()
  const visit = (claimId: string, depth: number): void => {
    if (depth > 4) return
    const claim = claims.get(claimId)
    if (!claim) return
    for (const evidence of claim.evidence) {
      if (evidence.kind === 'event') ids.add(evidence.event_id)
      if (evidence.kind === 'seq_range') {
        for (let seq = evidence.from_seq; seq <= evidence.to_seq; seq += 1) {
          ids.add(`ev_${String(seq).padStart(7, '0')}`)
        }
      }
    }
    for (const dependency of claim.depends_on) visit(dependency, depth + 1)
  }
  for (const claimId of overlayClaimIds(overlay)) visit(claimId, 0)
  return [...ids].sort()
}

export function latestVerdicts(verdicts: Verdict[]): Map<string, Verdict> {
  const latest = new Map<string, Verdict>()
  for (const verdict of verdicts) {
    const current = latest.get(verdict.claim_id)
    if (
      !current ||
      verdict.attempt > current.attempt ||
      (verdict.attempt === current.attempt && verdict.verdict_id > current.verdict_id)
    ) {
      latest.set(verdict.claim_id, verdict)
    }
  }
  return latest
}

export function isVerified(claimId: string, latest: Map<string, Verdict>): boolean {
  return latest.get(claimId)?.status === 'verified'
}

export function hudCounters(
  claims: Claim[],
  verdicts: Verdict[],
  shown: OverlayEnvelope[],
): HudCounters {
  const latest = latestVerdicts(verdicts)
  const shownClaims = new Set<string>()
  for (const item of shown) {
    if (!SHOWN_DISPOSITIONS.has(item.overlay.disposition)) continue
    for (const claimId of overlayClaimIds(item.overlay)) shownClaims.add(claimId)
  }
  const unverified = [...shownClaims].filter((claimId) => !isVerified(claimId, latest)).sort()
  return {
    claims_verified: [...latest.values()].filter((v) => v.status === 'verified').length,
    claims_rejected: [...latest.values()].filter((v) => v.status === 'rejected').length,
    claims_rewritten: claims.filter((claim) => claim.supersedes !== undefined).length,
    claims_shown: shownClaims.size,
    overlays_shown: shown.filter((item) => SHOWN_DISPOSITIONS.has(item.overlay.disposition)).length,
    unverified_shown: unverified.length,
    unverified_shown_claim_ids: unverified,
  }
}

/** The ids behind each transparency counter, so a counter can be drilled into. */
export function hudCounterBuckets(
  claims: Claim[],
  verdicts: Verdict[],
  shown: OverlayEnvelope[],
): HudBuckets {
  const latest = latestVerdicts(verdicts)
  const shownClaims = new Set<string>()
  const overlays: string[] = []
  for (const item of shown) {
    if (!SHOWN_DISPOSITIONS.has(item.overlay.disposition)) continue
    overlays.push(item.overlay.overlay_id)
    for (const claimId of overlayClaimIds(item.overlay)) shownClaims.add(claimId)
  }
  const byStatus = (status: string) =>
    [...latest.entries()]
      .filter(([, verdict]) => verdict.status === status)
      .map(([claimId]) => claimId)
      .sort()
  return {
    verified: byStatus('verified'),
    rejected: byStatus('rejected'),
    rewritten: claims
      .filter((claim) => claim.supersedes !== undefined)
      .map((claim) => claim.claim_id)
      .sort(),
    shown: [...shownClaims].sort(),
    overlays: overlays.sort(),
    unverified: [...shownClaims].filter((claimId) => !isVerified(claimId, latest)).sort(),
  }
}

/**
 * Merge the server's authoritative HUD with the client's cumulative view.
 * Later SSE overlays are only known client-side, so each figure takes the max;
 * the unverified count and its id list are derived from the same merged set.
 */
export function mergeHudCounters(authoritative: HudCounters | null, local: HudCounters): HudCounters {
  if (!authoritative) return local
  const ids = [
    ...new Set([...authoritative.unverified_shown_claim_ids, ...local.unverified_shown_claim_ids]),
  ].sort()
  const unverified = Math.max(authoritative.unverified_shown, local.unverified_shown, ids.length)
  return {
    claims_verified: Math.max(authoritative.claims_verified, local.claims_verified),
    claims_rejected: Math.max(authoritative.claims_rejected, local.claims_rejected),
    claims_rewritten: Math.max(authoritative.claims_rewritten, local.claims_rewritten),
    claims_shown: Math.max(authoritative.claims_shown, local.claims_shown),
    overlays_shown: Math.max(authoritative.overlays_shown, local.overlays_shown),
    unverified_shown: unverified,
    unverified_shown_claim_ids: ids,
  }
}

function ms(value: string): number {
  return new Date(value).getTime()
}

/** A browser receive delta above this is clock skew or a fixture artifact. */
const CLIENT_LATENCY_MAX_MS = 60_000

function percentile(values: number[], pct: number): number | null {
  if (values.length === 0) return null
  const ordered = [...values].sort((a, b) => a - b)
  // Half-up nearest rank; mirrored by services/api/src/api/views.py::_percentile_rank.
  const rank = Math.max(0, Math.min(ordered.length - 1, Math.floor((pct / 100) * (ordered.length - 1) + 0.5)))
  return Math.round(ordered[rank] * 100) / 100
}

export function latencyStats(
  shown: OverlayEnvelope[],
  receivedAt: Record<string, number> = {},
): LatencyStats & { client_p50_ms: number | null } {
  const totals: number[] = []
  const client: number[] = []
  const stages: Record<string, number[]> = { interpret: [], explain: [], verify: [], render: [] }
  let last: number | null = null
  for (const item of shown) {
    const latency = item.overlay.latency
    if (!latency) continue
    const total = ms(latency.compiled_at) - ms(latency.event_emitted_at)
    totals.push(total)
    last = total
    for (const stage of Object.keys(stages)) stages[stage].push(latency.stages_ms[stage as keyof typeof latency.stages_ms])
    const received = receivedAt[item.overlay.overlay_id]
    if (received !== undefined) {
      const delta = received - ms(latency.compiled_at)
      // Fixture and replay documents can carry historical compile times; only a
      // plausible in-session delta is browser receive latency, not clock skew.
      if (delta >= 0 && delta <= CLIENT_LATENCY_MAX_MS) client.push(delta)
    }
  }
  return {
    count: totals.length,
    p50_ms: percentile(totals, 50),
    p95_ms: percentile(totals, 95),
    last_ms: last,
    stages_p50_ms: Object.fromEntries(
      Object.entries(stages).map(([stage, values]) => [stage, percentile(values, 50)]),
    ),
    client_p50_ms: percentile(client, 50),
  }
}

export function formatWindow(window: { from_ms: number; to_ms: number }): string {
  return `${(window.from_ms / 1000).toFixed(1)}s–${(window.to_ms / 1000).toFixed(1)}s`
}

export function entityLabel(ref: { entity_type: string; entity_id: string }): string {
  return `${ref.entity_type} ${ref.entity_id}`
}

export function describeAssertion(assertion: Claim['assertion']): string {
  switch (assertion.kind) {
    case 'event_occurred':
      return `${assertion.event_type} by ${assertion.subject ? entityLabel(assertion.subject) : 'the match'} in ${formatWindow(assertion.window)}`
    case 'metric_value':
      return `${entityLabel(assertion.subject)} ${assertion.metric} ${assertion.op} ${assertion.value}${
        assertion.tolerance !== undefined ? ` ±${assertion.tolerance}` : ''
      } over ${formatWindow(assertion.window)}`
    case 'metric_comparison':
      return `${entityLabel(assertion.left)} vs ${entityLabel(assertion.right)}: ${assertion.metric} is ${assertion.relation} over ${formatWindow(assertion.window)}`
    case 'metric_trend':
      return `${entityLabel(assertion.subject)} ${assertion.metric} ${assertion.direction} between ${formatWindow(assertion.baseline_window)} and ${formatWindow(assertion.comparison_window)}`
    case 'causal_explanation':
      return `Because ${assertion.cause_claim_id}, ${assertion.effect_claim_id}: ${assertion.mechanism}`
    default:
      return 'unknown assertion'
  }
}

const UNIT_LABELS: Record<string, string> = {
  count: '',
  xg: ' xG',
  pct: '%',
  m: ' m',
  ratio: '',
  index: '',
  km: ' km',
  kmh: ' km/h',
}

export function formatMetricValue(value: number, unit: string): string {
  if (unit === 'count') return String(Math.round(value))
  const rounded = Math.round(value * 100) / 100
  return `${rounded}${UNIT_LABELS[unit] ?? ` ${unit}`}`
}

export function formatNumber(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '–'
  return String(Math.round(value * 100) / 100)
}

export function verdictLabel(verdict: Verdict | null): string {
  if (!verdict) return 'no verdict'
  const codes = verdict.failure_codes.length > 0 ? ` (${verdict.failure_codes.join(', ')})` : ''
  return `${verdict.status}${codes}`
}

export function renderingFor(claim: Claim, lang: string) {
  return claim.renderings.find((rendering) => rendering.lang === lang)
}

/** True when every text rendering the overlay shows has been human reviewed. */
export function claimsReviewed(claimIds: string[], claims: Map<string, Claim>, lang: string): boolean {
  if (claimIds.length === 0) return true
  return claimIds.every((claimId) => {
    const claim = claims.get(claimId)
    if (!claim) return false
    const rendering = renderingFor(claim, lang)
    return rendering !== undefined && rendering.human_reviewed
  })
}

export function activePlayerTags(shown: OverlayEnvelope[]): { overlayId: string; playerId: string; indicator: { metric: string; threshold: number; observed: number } | null }[] {
  return shown
    .filter((item) => item.overlay.kind === 'player_tag')
    .map((item) => {
      const overlay = item.overlay as Extract<Overlay, { kind: 'player_tag' }>
      return {
        overlayId: overlay.overlay_id,
        playerId: overlay.payload.player_id,
        indicator: overlay.payload.indicator ?? null,
      }
    })
}
