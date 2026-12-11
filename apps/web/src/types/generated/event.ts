/**
 * One line of the match stream (JSONL). Discriminated by `type`. Pitch geometry, ids and clock semantics are defined in common.
 */
export type MatchEventV1 =
  | Event__MatchMetadataEvent
  | Event__PeriodStartEvent
  | Event__PeriodEndEvent
  | Event__PassEvent
  | Event__ShotEvent
  | Event__TackleEvent
  | Event__PossessionChangeEvent
  | Event__PressureEvent
  | Event__FoulEvent
  | Event__CardEvent
  | Event__SubstitutionEvent
  | Event__TrackingFrameEvent;
export type Event__MatchMetadataEvent = Event__Envelope & {
  type: 'match_metadata';
  payload: Event__MatchMetadataPayload;
  period?: 0;
  team_id?: never;
  player_id?: never;
  location?: never;
  possession_id?: never;
};
/**
 * Major 1 only. Minor bumps are additive; patch bumps are docs/clarifications.
 */
export type Common__SchemaVersion = string;
/**
 * 'ev_' + seq zero-padded to 7 digits. Enforced by the semantic check, not by the schema.
 */
export type Common__EventId = string;
export type Common__MatchId = string;
/**
 * Gapless, strictly increasing per match, starting at 1.
 */
export type Common__Seq = number;
/**
 * 0 = pre-match (metadata only), 1-2 = regulation, 3-4 = extra time.
 */
export type Common__Period = 0 | 1 | 2 | 3 | 4;
/**
 * Milliseconds on the continuous match clock (stoppage included, never reset between periods).
 */
export type Common__MatchTimeMs = number;
export type Common__PossessionId = string;
export type Common__TeamId = string;
export type Common__PlayerId = string;
export type Event__PeriodStartEvent = Event__Envelope & {
  type: 'period_start';
  payload: Event__PeriodStartPayload;
  period?: 1 | 2 | 3 | 4;
  team_id?: never;
  player_id?: never;
  location?: never;
  possession_id?: never;
};
export type Event__PeriodEndEvent = Event__Envelope & {
  type: 'period_end';
  payload: Event__PeriodEndPayload;
  period?: 1 | 2 | 3 | 4;
  team_id?: never;
  player_id?: never;
  location?: never;
  possession_id?: never;
};
export type Event__PassEvent = Event__Envelope & {
  type: 'pass';
  payload: Event__PassPayload;
  period?: 1 | 2 | 3 | 4;
};
export type Event__ShotEvent = Event__Envelope & {
  type: 'shot';
  payload: Event__ShotPayload;
  period?: 1 | 2 | 3 | 4;
};
export type Common__Probability = number;
export type Common__SpeedKmh = number;
export type Event__TackleEvent = Event__Envelope & {
  type: 'tackle';
  payload: Event__TacklePayload;
  period?: 1 | 2 | 3 | 4;
};
export type Event__PossessionChangeEvent = Event__Envelope & {
  type: 'possession_change';
  payload: Event__PossessionChangePayload;
  period?: 1 | 2 | 3 | 4;
  player_id?: never;
};
export type Event__PressureEvent = Event__Envelope & {
  type: 'pressure';
  payload: Event__PressurePayload;
  period?: 1 | 2 | 3 | 4;
};
export type Event__FoulEvent = Event__Envelope & {
  type: 'foul';
  payload: Event__FoulPayload;
  period?: 1 | 2 | 3 | 4;
};
export type Event__CardEvent = Event__Envelope & {
  type: 'card';
  payload: Event__CardPayload;
  period?: 1 | 2 | 3 | 4;
};
export type Event__SubstitutionEvent = Event__Envelope & {
  type: 'substitution';
  payload: Event__SubstitutionPayload;
  period?: 1 | 2 | 3 | 4;
  player_id?: never;
  location?: never;
  possession_id?: never;
};
export type Event__TrackingFrameEvent = Event__Envelope & {
  type: 'tracking_frame';
  payload: Event__TrackingFramePayload;
  period?: 1 | 2 | 3 | 4;
  team_id?: never;
  player_id?: never;
  location?: never;
  possession_id?: never;
};

export interface Event__Envelope {
  schema_version: Common__SchemaVersion;
  event_id: Common__EventId;
  match_id: Common__MatchId;
  seq: Common__Seq;
  type:
    | 'match_metadata'
    | 'period_start'
    | 'period_end'
    | 'pass'
    | 'shot'
    | 'tackle'
    | 'possession_change'
    | 'pressure'
    | 'foul'
    | 'card'
    | 'substitution'
    | 'tracking_frame';
  period: Common__Period;
  match_time_ms: Common__MatchTimeMs;
  /**
   * Wall-clock time the generator emitted the event. Used only for latency measurement; excluded from the determinism guarantee.
   */
  emitted_at?: string;
  possession_id?: Common__PossessionId;
  team_id?: Common__TeamId;
  player_id?: Common__PlayerId;
  location?: Common__PitchPoint;
  payload: {};
}
/**
 * Meters. Origin bottom-left, x along the 105 m length, y along the 68 m width. Absolute pitch coordinates (never flipped per team).
 */
export interface Common__PitchPoint {
  x: number;
  y: number;
}
export interface Event__MatchMetadataPayload {
  synthetic: true;
  competition: string;
  venue?: string;
  /**
   * @minItems 2
   * @maxItems 2
   */
  teams: [
    {
      team_id: Common__TeamId;
      name: string;
      short_name: string;
      side: 'home' | 'away';
      primary_color: string;
    },
    {
      team_id: Common__TeamId;
      name: string;
      short_name: string;
      side: 'home' | 'away';
      primary_color: string;
    }
  ];
  /**
   * @minItems 22
   * @maxItems 40
   */
  players:
    | [
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        }
      ]
    | [
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        }
      ]
    | [
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        }
      ]
    | [
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        }
      ]
    | [
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        }
      ]
    | [
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        }
      ]
    | [
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        }
      ]
    | [
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        }
      ]
    | [
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        }
      ]
    | [
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        }
      ]
    | [
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        }
      ]
    | [
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        }
      ]
    | [
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        }
      ]
    | [
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        }
      ]
    | [
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        }
      ]
    | [
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        }
      ]
    | [
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        }
      ]
    | [
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        }
      ]
    | [
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        },
        {
          player_id: Common__PlayerId;
          team_id: Common__TeamId;
          name: string;
          shirt_number: number;
          position: 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST';
          starter: boolean;
        }
      ];
  generator: {
    name: string;
    version: string;
    seed: number;
  };
  tracking_hz: number;
  pitch: {
    length_m: 105;
    width_m: 68;
  };
}
export interface Event__PeriodStartPayload {
  home_attacking_towards: '+x' | '-x';
}
export interface Event__PeriodEndPayload {
  added_time_ms: number;
  is_final: boolean;
}
export interface Event__PassPayload {
  receiver_id: Common__PlayerId | null;
  end_location: Common__PitchPoint;
  outcome: 'complete' | 'incomplete' | 'intercepted' | 'out_of_play';
  height: 'ground' | 'low' | 'high';
  body_part: 'foot' | 'head' | 'other';
  set_piece: 'none' | 'kick_off' | 'throw_in' | 'free_kick' | 'corner' | 'goal_kick';
}
export interface Event__ShotPayload {
  outcome: 'goal' | 'saved' | 'blocked' | 'off_target' | 'post';
  body_part: 'foot' | 'head' | 'other';
  situation: 'open_play' | 'counter' | 'set_piece' | 'penalty';
  xg: Common__Probability;
  xg_model: string;
  ball_speed_kmh: Common__SpeedKmh;
  target: {
    y: number;
    z: number;
  } | null;
  goalkeeper_id: Common__PlayerId | null;
  assist_event_id: Common__EventId | null;
}
export interface Event__TacklePayload {
  outcome: 'won' | 'lost';
  tackled_player_id: Common__PlayerId;
}
export interface Event__PossessionChangePayload {
  cause: 'kick_off' | 'tackle' | 'interception' | 'incomplete_pass' | 'out_of_play' | 'foul' | 'shot' | 'loose_ball';
  previous_team_id: Common__TeamId | null;
}
export interface Event__PressurePayload {
  target_player_id: Common__PlayerId;
  distance_m: number;
  duration_ms: number;
  forced_turnover: boolean;
}
export interface Event__FoulPayload {
  fouled_player_id: Common__PlayerId;
}
export interface Event__CardPayload {
  card: 'yellow' | 'red';
  reason: 'foul' | 'dissent' | 'time_wasting' | 'handball' | 'other';
}
export interface Event__SubstitutionPayload {
  player_off_id: Common__PlayerId;
  player_on_id: Common__PlayerId;
}
export interface Event__TrackingFramePayload {
  frame_index: number;
  ball: {
    x: number;
    y: number;
    z: number;
    speed_kmh: Common__SpeedKmh;
  };
  /**
   * @minItems 1
   * @maxItems 22
   */
  players: [
    {
      player_id: Common__PlayerId;
      x: number;
      y: number;
      speed_kmh: number;
    },
    ...{
      player_id: Common__PlayerId;
      x: number;
      y: number;
      speed_kmh: number;
    }[]
  ];
}
