/**
 * Major 1 only. Minor bumps are additive; patch bumps are docs/clarifications.
 */
export type Common__SchemaVersion = string;
/**
 * Personalization profile id. The profile schema is defined with shared state.
 */
export type Common__ProfileId = string;
/**
 * BCP-47 subset, e.g. en, sw, sw-KE, fr.
 */
export type Common__Lang = string;
export type Common__TeamId = string;
export type Common__PlayerId = string;
/**
 * Registry of metrics the stats engine computes and the Verifier recomputes. Definitions live in README.md.
 */
export type Common__MetricId =
  | 'goals'
  | 'shots'
  | 'shots_on_target'
  | 'xg'
  | 'passes'
  | 'pass_accuracy_pct'
  | 'avg_pass_length_m'
  | 'avg_pass_difficulty'
  | 'possession_pct'
  | 'tackles_won'
  | 'pressures'
  | 'ppda'
  | 'control_index'
  | 'pressure_index'
  | 'rhythm_index'
  | 'distance_km'
  | 'top_speed_kmh'
  | 'sprints'
  | 'max_ball_speed_kmh'
  | 'max_shot_speed_kmh';

/**
 * Who an overlay stream or recap is personalized for. Contains no personal data: only preferences.
 */
export interface PersonalizationProfileV1 {
  schema_version: Common__SchemaVersion;
  profile_id: Common__ProfileId;
  mode: 'casual' | 'analyst' | 'broadcaster';
  lang: Common__Lang;
  /**
   * @maxItems 2
   */
  favorite_team_ids: [] | [Common__TeamId] | [Common__TeamId, Common__TeamId];
  /**
   * @maxItems 3
   */
  favorite_player_ids:
    | []
    | [Common__PlayerId]
    | [Common__PlayerId, Common__PlayerId]
    | [Common__PlayerId, Common__PlayerId, Common__PlayerId];
  /**
   * none = whole match. player = follow one player throughout. metric = one performance metric the viewer cares about.
   */
  focus:
    | {
        kind: 'none';
      }
    | {
        kind: 'player';
        player_id: Common__PlayerId;
      }
    | {
        kind: 'metric';
        metric: Common__MetricId;
      };
  /**
   * Overlay density. Shown overlays for this profile must have priority >= 70 (minimal), 40 (standard) or 0 (rich).
   */
  density: 'minimal' | 'standard' | 'rich';
}
