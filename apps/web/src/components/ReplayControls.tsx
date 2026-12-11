/** Play, pause, speed and seek. Controls are dumb; the API owns the clock. */
import { useEffect, useState } from 'react'
import { SPEEDS, formatClock } from '../lib/clock'
import type { ReplayState } from '../types/app'

interface ReplayControlsProps {
  replay: ReplayState
  /** Interpolated match clock; the seek label follows it so both clocks agree. */
  clockMs?: number
  busy?: boolean
  onAction: (action: 'play' | 'pause' | 'speed' | 'seek', options?: { speed?: number; match_time_ms?: number }) => void
}

export function ReplayControls({ replay, clockMs, busy = false, onAction }: ReplayControlsProps) {
  const [seek, setSeek] = useState(replay.position_ms)
  const [dragging, setDragging] = useState(false)
  useEffect(() => {
    if (!dragging && !busy) setSeek(clockMs ?? replay.position_ms)
  }, [clockMs, replay.position_ms, dragging, busy])
  return (
    <div className="replay-controls" data-testid="replay-controls">
      <button
        type="button"
        className="primary"
        disabled={busy}
        onClick={() => onAction(replay.playing ? 'pause' : 'play')}
        aria-label={replay.playing ? 'Pause replay' : 'Play replay'}
      >
        {replay.playing ? '❚❚ Pause' : '▶ Play'}
      </button>
      <div className="speed-group" role="group" aria-label="Replay speed">
        {SPEEDS.map((speed) => (
          <button
            key={speed}
            type="button"
            className={replay.speed === speed ? 'chip active' : 'chip'}
            aria-pressed={replay.speed === speed}
            disabled={busy}
            onClick={() => onAction('speed', { speed })}
          >
            {speed}x
          </button>
        ))}
      </div>
      <label className="seek">
        <span>Seek</span>
        <input
          type="range"
          min={0}
          max={replay.duration_ms}
          step={1000}
          value={seek}
          disabled={busy}
          aria-valuetext={formatClock(seek)}
          onPointerDown={() => setDragging(true)}
          onChange={(event) => setSeek(Number(event.target.value))}
          onPointerUp={() => {
            setDragging(false)
            onAction('seek', { match_time_ms: seek })
          }}
          onKeyDown={() => setDragging(true)}
          onKeyUp={(event) => {
            if (['ArrowLeft', 'ArrowRight', 'Home', 'End', 'PageUp', 'PageDown'].includes(event.key)) {
              setDragging(false)
              onAction('seek', { match_time_ms: seek })
            }
          }}
        />
        <span className="muted small">
          {formatClock(seek)} / {formatClock(replay.duration_ms)}
        </span>
      </label>
    </div>
  )
}
