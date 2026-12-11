/** Real frozen contract examples, loaded from disk for component and selector tests. */
import { existsSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import type { Claim, MatchEvent, Overlay, Profile, Recap, Verdict } from '../types/contracts'
import type { MatchState } from '../types/contracts'
import type { OverlayEnvelope } from '../types/app'

function findExampleDir(): string {
  let current = process.cwd()
  for (let depth = 0; depth < 6; depth += 1) {
    const candidate = resolve(current, 'contracts', 'examples', 'valid')
    if (existsSync(candidate)) return candidate
    current = resolve(current, '..')
  }
  throw new Error('contracts/examples/valid not found from ' + process.cwd())
}

export const EXAMPLE_DIR = findExampleDir()

function readJson<T>(name: string): T {
  return JSON.parse(readFileSync(resolve(EXAMPLE_DIR, name), 'utf8')) as T
}

function readJsonl<T>(name: string): T[] {
  return readFileSync(resolve(EXAMPLE_DIR, name), 'utf8')
    .split('\n')
    .filter((line) => line.trim().length > 0)
    .map((line) => JSON.parse(line) as T)
}

export const events = readJsonl<MatchEvent>('match_stream.jsonl')
export const claims = readJson<Claim[]>('claims.json')
export const verdicts = readJson<Verdict[]>('verdicts.json')
export const overlays = readJsonl<Overlay>('overlays.jsonl')
export const profiles = readJson<Profile[]>('profiles.json')
export const matchState = readJson<MatchState>('match_state.json')
export const recap = readJson<Recap>('recap.json')

export const claimsById = new Map(claims.map((claim) => [claim.claim_id, claim]))

export function envelope(overlay: Overlay, humanReviewed = true): OverlayEnvelope {
  return {
    overlay,
    human_reviewed: humanReviewed,
    start_ms: overlay.timing.start_ms,
    end_ms: overlay.timing.start_ms + overlay.timing.duration_ms,
  }
}

export const overlaysById = new Map(overlays.map((overlay) => [overlay.overlay_id, overlay]))

export function overlay(id: string): Overlay {
  const found = overlaysById.get(id)
  if (!found) throw new Error(`no overlay ${id}`)
  return found
}

export function claim(id: string): Claim {
  const found = claimsById.get(id)
  if (!found) throw new Error(`no claim ${id}`)
  return found
}

export function verdictFor(claimId: string): Verdict {
  const found = verdicts.find((verdict) => verdict.claim_id === claimId)
  if (!found) throw new Error(`no verdict for ${claimId}`)
  return found
}

export const metadata = events[0] as Extract<MatchEvent, { type: 'match_metadata' }>
export const teams = metadata.payload.teams
export const roster = metadata.payload.players

/** A deterministic demo injection built from the frozen example documents. */
export function fakeInjection() {
  const original = claim('cl_0000001')
  const baseVerdict = verdictFor('cl_0000001')
  const corrupted = {
    ...original,
    claim_id: 'cl_9000001',
    assertion: { ...original.assertion, kind: 'metric_value', value: 0.36 },
    renderings: original.renderings.map((rendering) =>
      rendering.lang === 'en' ? { ...rendering, text: rendering.text.replace('0.31', '0.36') } : rendering,
    ),
  } as Claim
  const rejection = {
    ...baseVerdict,
    verdict_id: 'vd_9000001',
    claim_id: corrupted.claim_id,
    attempt: 2,
    status: 'rejected',
    failure_codes: ['wrong_value'],
    rewrite_hint: 'Use the recomputed value.',
  } as Verdict
  const rewritten = { ...original, claim_id: 'cl_9000002', supersedes: corrupted.claim_id } as Claim
  const verification = {
    ...baseVerdict,
    verdict_id: 'vd_9000002',
    claim_id: rewritten.claim_id,
    attempt: 3,
    status: 'verified',
    failure_codes: [],
  } as Verdict
  return {
    operator: 'perturb_value',
    failure_code: 'wrong_value',
    original_claim: original,
    corrupted_claim: corrupted,
    rejection,
    rewrite_hint: 'Use the recomputed value.',
    rewritten_claim: rewritten,
    verification,
    shown: false,
  }
}
