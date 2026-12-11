import { describe, expect, it } from 'vitest'
import { events } from '../test/fixtures'
import { framesFromEvents, positionsAt } from './tracking'

const frames = framesFromEvents(events)

describe('framesFromEvents', () => {
  it('extracts tracking frames in match order', () => {
    expect(frames.map((frame) => frame.frame_index)).toEqual([0, 1])
    expect(frames.map((frame) => frame.match_time_ms)).toEqual([8000, 8200])
    expect(frames[0].players.map((player) => player.player_id)).toEqual(['p_205', 'p_207', 'p_110'])
  })

  it('ignores every other event type', () => {
    expect(frames).toHaveLength(2)
  })
})

describe('positionsAt', () => {
  it('returns the exact frame on a frame timestamp', () => {
    const first = positionsAt(frames, 8000)
    expect(first.players.find((player) => player.player_id === 'p_205')?.x).toBe(73.1)
    expect(first.ball?.x).toBe(73)
  })

  it('interpolates halfway between frames', () => {
    const middle = positionsAt(frames, 8100)
    const player = middle.players.find((entry) => entry.player_id === 'p_205')
    expect(player?.x).toBeCloseTo((73.1 + 72.9) / 2, 6)
    expect(player?.y).toBeCloseTo((41.0 + 40.9) / 2, 6)
    expect(middle.ball?.x).toBeCloseTo((73.0 + 70.4) / 2, 6)
  })

  it('clamps before and after the tracked range', () => {
    expect(positionsAt(frames, 0).players[0].x).toBe(73.1)
    expect(positionsAt(frames, 999_999).players[0].x).toBe(72.9)
  })

  it('handles no frames', () => {
    expect(positionsAt([], 1000)).toEqual({ players: [], ball: null })
  })
})
