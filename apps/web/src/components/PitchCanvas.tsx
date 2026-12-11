/** The pitch: SVG markings plus interpolated players and ball from tracking frames. */
import { positionsAt, type Frame } from '../lib/tracking'

export interface RosterPlayer {
  player_id: string
  team_id: string
  name: string
  shirt_number: number
  position: string
}

export interface TeamInfo {
  team_id: string
  name: string
  short_name: string
  side: string
  primary_color: string
}

interface PitchCanvasProps {
  frames: Frame[]
  clockMs: number
  teams: TeamInfo[]
  roster: RosterPlayer[]
  highlightEventIds?: string[]
  eventLocations?: Map<string, { x: number; y: number }>
  focusPlayerIds?: string[]
}

const LENGTH = 105
const WIDTH = 68

function toSvg(x: number, y: number): { cx: number; cy: number } {
  return { cx: x, cy: WIDTH - y }
}

export function PitchCanvas({
  frames,
  clockMs,
  teams,
  roster,
  highlightEventIds = [],
  eventLocations = new Map(),
  focusPlayerIds = [],
}: PitchCanvasProps) {
  const { players, ball } = positionsAt(frames, clockMs)
  const teamColor = new Map(teams.map((team) => [team.team_id, team.primary_color]))
  const playerTeam = new Map(roster.map((player) => [player.player_id, player.team_id]))
  const playerName = new Map(roster.map((player) => [player.player_id, player.name]))
  const focused = new Set(focusPlayerIds)
  const highlights = highlightEventIds
    .map((id) => eventLocations.get(id))
    .filter((location): location is { x: number; y: number } => location !== undefined)

  const ballPoint = ball ? toSvg(ball.x, ball.y) : null

  return (
    <div className="pitch-wrap">
      <svg
        className="pitch"
        viewBox={`0 0 ${LENGTH} ${WIDTH}`}
        role="img"
        aria-label="Pitch replay"
        data-testid="pitch"
      >
        <title>Pitch replay</title>
        <desc>
          {`Football pitch, 105 by 68 metres, at ${(clockMs / 1000).toFixed(1)} seconds. ` +
            `${players.length} players tracked${ball ? `, ball at ${ball.x.toFixed(1)}, ${ball.y.toFixed(1)} metres` : ''}.`}
        </desc>
        <rect className="pitch-turf" x={0} y={0} width={LENGTH} height={WIDTH} rx={1} />
        <g className="pitch-markings" aria-hidden="true">
          <rect x={0.5} y={0.5} width={LENGTH - 1} height={WIDTH - 1} fill="none" />
          <line x1={LENGTH / 2} y1={0} x2={LENGTH / 2} y2={WIDTH} />
          <circle cx={LENGTH / 2} cy={WIDTH / 2} r={9.15} fill="none" />
          <circle cx={LENGTH / 2} cy={WIDTH / 2} r={0.4} />
          <rect x={0} y={WIDTH / 2 - 20.16} width={16.5} height={40.32} fill="none" />
          <rect x={LENGTH - 16.5} y={WIDTH / 2 - 20.16} width={16.5} height={40.32} fill="none" />
          <rect x={0} y={WIDTH / 2 - 9.16} width={5.5} height={18.32} fill="none" />
          <rect x={LENGTH - 5.5} y={WIDTH / 2 - 9.16} width={5.5} height={18.32} fill="none" />
          <rect x={-1} y={WIDTH / 2 - 3.66} width={1} height={7.32} />
          <rect x={LENGTH} y={WIDTH / 2 - 3.66} width={1} height={7.32} />
        </g>
        {highlights.map((location, index) => {
          const point = toSvg(location.x, location.y)
          return (
            <circle
              key={`highlight-${index}`}
              className="pitch-highlight"
              cx={point.cx}
              cy={point.cy}
              r={3.2}
              data-testid="pitch-highlight"
            />
          )
        })}
        {players.map((player) => {
          const point = toSvg(player.x, player.y)
          const teamId = playerTeam.get(player.player_id)
          return (
            <g
              key={player.player_id}
              className={`pitch-player${focused.has(player.player_id) ? ' focused' : ''}`}
              data-testid={`player-${player.player_id}`}
            >
              <circle cx={point.cx} cy={point.cy} r={1.15} fill={teamId ? teamColor.get(teamId) ?? '#888' : '#888'} />
              <text x={point.cx} y={point.cy + 0.4} textAnchor="middle">
                {player.player_id.replace('p_', '')}
              </text>
              <title>{`${playerName.get(player.player_id) ?? player.player_id} at ${player.x.toFixed(1)}, ${player.y.toFixed(1)}`}</title>
            </g>
          )
        })}
        {ballPoint && (
          <circle
            className="pitch-ball"
            cx={ballPoint.cx}
            cy={ballPoint.cy}
            r={0.8}
            data-testid="ball"
            data-x={ball?.x.toFixed(2)}
            data-y={ball?.y.toFixed(2)}
          />
        )}
      </svg>
      <ul className="visually-hidden" aria-label="Player positions">
        {players.map((player) => (
          <li key={player.player_id}>
            {`${playerName.get(player.player_id) ?? player.player_id}: ${player.x.toFixed(1)} metres across, ${player.y.toFixed(1)} metres up.`}
          </li>
        ))}
      </ul>
    </div>
  )
}
