import { describe, expect, it } from 'vitest'
import { clamp, formatClock, interpolateClock, periodLabel } from './clock'

describe('interpolateClock', () => {
  it('does not advance while paused', () => {
    expect(interpolateClock({ position_ms: 5000, playing: false, speed: 20 }, 1000)).toBe(5000)
  })

  it('advances by elapsed wall time times speed', () => {
    expect(interpolateClock({ position_ms: 5000, playing: true, speed: 20 }, 1000)).toBe(25_000)
  })

  it('ignores negative elapsed time', () => {
    expect(interpolateClock({ position_ms: 5000, playing: true, speed: 1 }, -500)).toBe(5000)
  })
})

describe('formatClock', () => {
  it('formats mm:ss and hours', () => {
    expect(formatClock(0)).toBe('00:00')
    expect(formatClock(61_000)).toBe('01:01')
    expect(formatClock(3_723_000)).toBe('1:02:03')
  })

  it('clamps negatives', () => {
    expect(formatClock(-5)).toBe('00:00')
  })
})

describe('periodLabel', () => {
  it('names the periods', () => {
    expect(periodLabel(0)).toBe('pre-match')
    expect(periodLabel(1)).toBe('1st half')
    expect(periodLabel(2)).toBe('2nd half')
    expect(periodLabel(3)).toBe('period 3')
  })
})

describe('clamp', () => {
  it('bounds a value', () => {
    expect(clamp(5, 0, 3)).toBe(3)
    expect(clamp(-2, 0, 3)).toBe(0)
    expect(clamp(2, 0, 3)).toBe(2)
  })
})
