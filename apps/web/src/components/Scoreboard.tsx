/** Scoreboard, clock and period from the match state. */
import { formatClock, periodLabel } from '../lib/clock'
import type { TeamInfo } from './PitchCanvas'

interface ScoreboardProps {
  teams: TeamInfo[]
  score: { team_id: string; goals: number }[]
  clockMs: number
  period: number
  status: string
}

export function Scoreboard({ teams, score, clockMs, period, status }: ScoreboardProps) {
  const goals = new Map(score.map((entry) => [entry.team_id, entry.goals]))
  const [home, away] = [...teams].sort((a, b) => (a.side === 'home' ? -1 : b.side === 'home' ? 1 : 0))
  return (
    <div className="scoreboard" data-testid="scoreboard" aria-live="polite">
      {home && (
        <span className="score-team">
          <span className="team-dot" style={{ background: home.primary_color }} aria-hidden="true" />
          {home.short_name} <strong data-testid="score-home">{goals.get(home.team_id) ?? 0}</strong>
        </span>
      )}
      <span className="score-clock" data-testid="clock">
        {formatClock(clockMs)}
      </span>
      {away && (
        <span className="score-team">
          <strong data-testid="score-away">{goals.get(away.team_id) ?? 0}</strong> {away.short_name}
          <span className="team-dot" style={{ background: away.primary_color }} aria-hidden="true" />
        </span>
      )}
      <span className="score-period">
        {periodLabel(period)} · {status}
      </span>
    </div>
  )
}
