import { describe, expect, it } from 'vitest'
import { claims, events, matchState, overlays, profiles, recap, verdicts } from '../test/fixtures'
import { validateDoc } from './validation'

describe('validateDoc', () => {
  it('accepts every frozen example document', () => {
    expect(events.flatMap((event) => validateDoc('event', event))).toEqual([])
    expect(claims.flatMap((claim) => validateDoc('claim', claim))).toEqual([])
    expect(verdicts.flatMap((verdict) => validateDoc('verdict', verdict))).toEqual([])
    expect(overlays.flatMap((overlay) => validateDoc('overlay', overlay))).toEqual([])
    expect(profiles.flatMap((profile) => validateDoc('profile', profile))).toEqual([])
    expect(validateDoc('matchstate', matchState)).toEqual([])
    expect(validateDoc('recap', recap)).toEqual([])
  })

  it('reports a path for an invalid document', () => {
    const broken = { ...events[1], match_time_ms: -1 }
    const errors = validateDoc('event', broken)
    expect(errors.length).toBeGreaterThan(0)
    expect(errors.join(' ')).toContain('match_time_ms')
  })

  it('rejects a document with an unknown field', () => {
    const broken = { ...claims[0], surprise: true }
    expect(validateDoc('claim', broken).join(' ')).toContain('surprise')
  })

  it('rejects an overlay of an unknown kind', () => {
    const broken = { ...overlays[0], kind: 'confetti' }
    expect(validateDoc('overlay', broken).length).toBeGreaterThan(0)
  })
})
