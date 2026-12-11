/** Match-clock helpers: pure functions so the replay logic is unit-testable. */
export interface ClockView {
  position_ms: number
  playing: boolean
  speed: number
  /** Server wall time of the last clock event (display only). */
  server_time?: string
  /** Local monotonic anchor (performance.now) when the last clock event arrived. */
  anchor?: number
}

export const SPEEDS = [1, 5, 20, 60] as const

export function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max)
}

/** Where the match clock is `elapsedMs` after the last server clock event. */
export function interpolateClock(clock: ClockView, elapsedMs: number): number {
  if (!clock.playing) return clock.position_ms
  return clock.position_ms + Math.max(0, elapsedMs) * clock.speed
}

/** mm:ss for a match clock, hours only when the match is that long. */
export function formatClock(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000))
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  const seconds = total % 60
  const mm = String(minutes).padStart(2, '0')
  const ss = String(seconds).padStart(2, '0')
  return hours > 0 ? `${hours}:${mm}:${ss}` : `${mm}:${ss}`
}

export function periodLabel(period: number): string {
  if (period === 1) return '1st half'
  if (period === 2) return '2nd half'
  if (period === 0) return 'pre-match'
  return `period ${period}`
}

/** Latest period at or before the clock; pre-match (0) until a period event happens. */
export function periodAt(events: { match_time_ms: number; period: number }[], clockMs: number): number {
  let period = 0
  for (const event of events) {
    if (event.match_time_ms > clockMs) break
    if (event.period > 0) period = event.period
  }
  return period
}
