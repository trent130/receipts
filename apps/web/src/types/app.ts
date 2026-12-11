/** Transport envelopes and view models the API returns around contract documents. */
import type { Claim, Overlay, Verdict } from './contracts'

export interface OverlayEnvelope {
  overlay: Overlay
  human_reviewed: boolean
  start_ms: number
  end_ms: number
}

export interface Injection {
  operator: string
  failure_code: string
  original_claim: Claim
  corrupted_claim: Claim
  rejection: Verdict
  rewrite_hint: string
  rewritten_claim: Claim
  verification: Verdict
  shown: boolean
}

export interface LineageItem {
  claim_id: string
  relation: 'depends_on' | 'supersedes' | 'superseded_by'
  claim: Claim
  verified: boolean
}

export interface ClaimDetail {
  claim: Claim
  latest_verdict: Verdict | null
  verdict_history: Verdict[]
  verifier_version: string | null
  recomputed_value: number | null
  verified: boolean
  usable: boolean
  lineage: LineageItem[]
}

export interface HudCounters {
  claims_verified: number
  claims_rejected: number
  claims_rewritten: number
  claims_shown: number
  overlays_shown: number
  unverified_shown: number
  unverified_shown_claim_ids: string[]
}

/** Claim/overlay ids behind each transparency counter, for the drill-down list. */
export interface HudBuckets {
  verified: string[]
  rejected: string[]
  rewritten: string[]
  shown: string[]
  overlays: string[]
  unverified: string[]
}

export interface LatencyStats {
  count: number
  p50_ms: number | null
  p95_ms: number | null
  last_ms: number | null
  stages_p50_ms: Record<string, number | null>
}

export interface ReplayState {
  playing: boolean
  speed: number
  position_ms: number
  duration_ms: number
}

export interface MatchSummary {
  match_id: string
  status: string
  teams: { team_id: string; name: string; short_name: string; side: string; primary_color: string }[]
  duration_ms: number
}

export interface DemoOperator {
  operator: string
  failure_code: string
  assertion_kinds: string[]
}
