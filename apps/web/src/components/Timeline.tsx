/** The event timeline along the replay track, with cited events highlighted. */
import type { MatchEvent } from '../types/contracts'

interface TimelineProps {
  events: MatchEvent[]
  durationMs: number
  clockMs: number
  highlightEventIds?: string[]
  onSeek?: (matchTimeMs: number) => void
}

const SKIP_TYPES = new Set(['match_metadata', 'period_start', 'period_end'])

export function Timeline({ events, durationMs, clockMs, highlightEventIds = [], onSeek }: TimelineProps) {
  const highlighted = new Set(highlightEventIds)
  const marked = events.filter((event) => !SKIP_TYPES.has(event.type))
  const span = Math.max(1, durationMs)
  return (
    <section className="timeline" aria-label="Match timeline" data-testid="timeline">
      <div className="timeline-head">
        <h2>Timeline</h2>
        <p className="muted small" data-testid="timeline-cited">
          {highlightEventIds.length > 0 ? `Cited: ${highlightEventIds.join(', ')}` : 'Select an evidence chip to highlight cited events.'}
        </p>
      </div>
      <div className="timeline-track" role="group" aria-label="Events on the match clock">
        <div
          className="timeline-playhead"
          data-testid="timeline-playhead"
          style={{ left: `${Math.min(100, (clockMs / span) * 100)}%` }}
          aria-hidden="true"
        />
        {marked.map((event) => {
          const left = Math.min(100, Math.max(0, (event.match_time_ms / span) * 100))
          const isHighlighted = highlighted.has(event.event_id)
          return (
            <button
              key={event.event_id}
              type="button"
              className={`timeline-event type-${event.type}${isHighlighted ? ' highlighted' : ''}`}
              style={{ left: `${left}%` }}
              data-testid={`timeline-event-${event.event_id}`}
              data-highlighted={isHighlighted}
              aria-label={`${event.event_id} ${event.type} at ${(event.match_time_ms / 1000).toFixed(1)}s${isHighlighted ? ', cited' : ''}`}
              title={`${event.event_id} · ${event.type} · ${(event.match_time_ms / 1000).toFixed(1)}s`}
              onClick={() => onSeek?.(event.match_time_ms)}
            >
              <span aria-hidden="true" />
            </button>
          )
        })}
      </div>
    </section>
  )
}
