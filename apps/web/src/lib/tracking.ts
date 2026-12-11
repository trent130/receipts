/** Tracking frames to animated pitch positions, with linear interpolation. */
import type { MatchEvent } from '../types/contracts'

export interface FramePlayer {
  player_id: string
  x: number
  y: number
  speed_kmh: number
}

export interface FrameBall {
  x: number
  y: number
  z: number
  speed_kmh: number
}

export interface Frame {
  match_time_ms: number
  frame_index: number
  players: FramePlayer[]
  ball: FrameBall
}

type TrackingEvent = Extract<MatchEvent, { type: 'tracking_frame' }>

export function isTrackingFrame(event: MatchEvent): event is TrackingEvent {
  return event.type === 'tracking_frame'
}

export function framesFromEvents(events: MatchEvent[]): Frame[] {
  return events
    .filter(isTrackingFrame)
    .map((event) => ({
      match_time_ms: event.match_time_ms,
      frame_index: event.payload.frame_index,
      players: event.payload.players.map((p) => ({
        player_id: p.player_id,
        x: p.x,
        y: p.y,
        speed_kmh: p.speed_kmh,
      })),
      ball: {
        x: event.payload.ball.x,
        y: event.payload.ball.y,
        z: event.payload.ball.z,
        speed_kmh: event.payload.ball.speed_kmh,
      },
    }))
    .sort((a, b) => a.match_time_ms - b.match_time_ms || a.frame_index - b.frame_index)
}

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t
}

export function positionsAt(frames: Frame[], clockMs: number): { players: FramePlayer[]; ball: FrameBall | null } {
  if (frames.length === 0) return { players: [], ball: null }
  if (clockMs <= frames[0].match_time_ms) {
    return { players: frames[0].players, ball: frames[0].ball }
  }
  const last = frames[frames.length - 1]
  if (clockMs >= last.match_time_ms) return { players: last.players, ball: last.ball }

  let index = 0
  while (index < frames.length - 1 && frames[index + 1].match_time_ms <= clockMs) index += 1
  const a = frames[index]
  const b = frames[index + 1]
  const span = b.match_time_ms - a.match_time_ms
  const t = span > 0 ? (clockMs - a.match_time_ms) / span : 0

  const byId = new Map(b.players.map((p) => [p.player_id, p]))
  const players: FramePlayer[] = []
  for (const player of a.players) {
    const next = byId.get(player.player_id)
    if (next) {
      players.push({
        player_id: player.player_id,
        x: lerp(player.x, next.x, t),
        y: lerp(player.y, next.y, t),
        speed_kmh: lerp(player.speed_kmh, next.speed_kmh, t),
      })
    } else {
      players.push(player)
    }
    byId.delete(player.player_id)
  }
  for (const player of byId.values()) players.push(player)

  return {
    players,
    ball: {
      x: lerp(a.ball.x, b.ball.x, t),
      y: lerp(a.ball.y, b.ball.y, t),
      z: lerp(a.ball.z, b.ball.z, t),
      speed_kmh: lerp(a.ball.speed_kmh, b.ball.speed_kmh, t),
    },
  }
}
