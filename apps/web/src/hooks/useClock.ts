/** Local interpolation between server clock events. */
import { useEffect, useState } from 'react'
import { interpolateClock, type ClockView } from '../lib/clock'

function now(): number {
  return typeof performance !== 'undefined' ? performance.now() : Date.now()
}

export function useMatchClock(clock: ClockView, tickMs = 100): number {
  const [tick, setTick] = useState(now)
  useEffect(() => {
    if (!clock.playing) return
    const handle = setInterval(() => setTick(now()), tickMs)
    return () => clearInterval(handle)
  }, [clock.playing, clock.anchor, clock.position_ms, clock.speed, tickMs])
  const anchor = clock.anchor ?? tick
  return interpolateClock(clock, tick - anchor)
}
