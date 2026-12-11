/** Personalization controls. Changing any control selects or creates a matching profile. */
import type { Profile } from '../types/contracts'
import type { Common__MetricId as MetricId } from '../types/contracts'
import type { RosterPlayer, TeamInfo } from './PitchCanvas'

export const METRICS = [
  'xg',
  'shots',
  'goals',
  'possession_pct',
  'pass_accuracy_pct',
  'control_index',
  'pressure_index',
  'rhythm_index',
  'tackles_won',
  'pressures',
  'top_speed_kmh',
  'distance_km',
] as const

export const MODES = ['casual', 'analyst', 'broadcaster'] as const
export const LANGS = ['en', 'sw', 'fr'] as const
export const DENSITIES = ['minimal', 'standard', 'rich'] as const

export type Preferences = Omit<Profile, 'schema_version' | 'profile_id'>

export function preferencesOf(profile: Profile | null): Preferences {
  if (!profile) {
    return {
      mode: 'analyst',
      lang: 'en',
      favorite_team_ids: [],
      favorite_player_ids: [],
      focus: { kind: 'none' },
      density: 'rich',
    }
  }
  const { schema_version: _version, profile_id: _id, ...preferences } = profile
  return preferences
}

interface ProfileBarProps {
  current: Profile | null
  teams: TeamInfo[]
  roster: RosterPlayer[]
  demoMode: boolean
  busy?: boolean
  onChange: (preferences: Preferences) => void
}

export function ProfileBar({ current, teams, roster, demoMode, busy = false, onChange }: ProfileBarProps) {
  const preferences = preferencesOf(current)
  const update = (patch: Partial<Preferences>) => onChange({ ...preferences, ...patch })

  return (
    <form className="profile-bar" aria-label="Personalization" onSubmit={(event) => event.preventDefault()} data-testid="profile-bar">
      <label>
        Mode
        <select
          value={preferences.mode}
          disabled={busy}
          onChange={(event) => update({ mode: event.target.value as Profile['mode'] })}
        >
          {MODES.map((mode) => (
            <option key={mode} value={mode}>
              {mode}
            </option>
          ))}
        </select>
      </label>
      <label>
        Language
        <select
          value={preferences.lang}
          disabled={busy}
          onChange={(event) => update({ lang: event.target.value })}
        >
          {LANGS.map((lang) => (
            <option key={lang} value={lang}>
              {lang === 'en' ? 'English' : lang === 'sw' ? 'Swahili' : 'French'}
            </option>
          ))}
        </select>
      </label>
      <label>
        Favourite team
        <select
          value={preferences.favorite_team_ids[0] ?? ''}
          disabled={busy}
          onChange={(event) => update({ favorite_team_ids: event.target.value ? [event.target.value] : [] })}
        >
          <option value="">None</option>
          {teams.map((team) => (
            <option key={team.team_id} value={team.team_id}>
              {team.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Favourite player
        <select
          value={preferences.favorite_player_ids[0] ?? ''}
          disabled={busy}
          onChange={(event) => update({ favorite_player_ids: event.target.value ? [event.target.value] : [] })}
        >
          <option value="">None</option>
          {roster.map((player) => (
            <option key={player.player_id} value={player.player_id}>
              {player.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Focus
        <select
          value={preferences.focus.kind === 'none' ? 'none' : `${preferences.focus.kind}:${preferences.focus.kind === 'player' ? preferences.focus.player_id : preferences.focus.metric}`}
          disabled={busy}
          onChange={(event) => {
            const [kind, value] = event.target.value.split(':')
            if (kind === 'player') update({ focus: { kind: 'player', player_id: value } })
            else if (kind === 'metric') update({ focus: { kind: 'metric', metric: value as MetricId } })
            else update({ focus: { kind: 'none' } })
          }}
        >
          <option value="none">Whole match</option>
          {roster.map((player) => (
            <option key={player.player_id} value={`player:${player.player_id}`}>
              Player: {player.name}
            </option>
          ))}
          {METRICS.map((metric) => (
            <option key={metric} value={`metric:${metric}`}>
              Metric: {metric}
            </option>
          ))}
        </select>
      </label>
      <label>
        Density
        <select
          value={preferences.density}
          disabled={busy}
          onChange={(event) => update({ density: event.target.value as Profile['density'] })}
        >
          {DENSITIES.map((density) => (
            <option key={density} value={density}>
              {density}
            </option>
          ))}
        </select>
      </label>
      <div className="profile-meta">
        {demoMode && <span className="badge demo">demo mode</span>}
        <span className="muted small" data-testid="current-profile">
          {current ? current.profile_id : 'no profile'}
        </span>
        {busy && <span className="muted small">switching…</span>}
      </div>
    </form>
  )
}
