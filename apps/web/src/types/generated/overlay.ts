/**
 * One line of the overlay stream (JSONL) consumed by the renderer. Resolved timeline: collisions are already decided, and dropped overlays are kept with a reason for audit.
 */
export type TimedOverlayInstructionV1 =
  Overlay__LowerThirdOverlay | Overlay__StatCardOverlay | Overlay__MomentumBarOverlay | Overlay__PlayerTagOverlay;
export type Overlay__LowerThirdOverlay = Overlay__Envelope & {
  kind: 'lower_third';
  payload: Overlay__LowerThirdPayload;
  source?: {
    claim_ids?: {
      [k: string]: unknown;
    };
  };
};
export type Overlay__Envelope = {
  schema_version: Common__SchemaVersion;
  overlay_id: Common__OverlayId;
  match_id: Common__MatchId;
  kind: 'lower_third' | 'stat_card' | 'momentum_bar' | 'player_tag';
  /**
   * scheduled = shown for its full duration. preempted = shown until `displaced_by` starts. dropped = never shown (kept for audit).
   */
  disposition: 'scheduled' | 'preempted' | 'dropped';
  displaced_by?: Common__OverlayId;
  drop_reason?: 'collision' | 'stale' | 'unverified';
  /**
   * Derived from the salience of the cited claims (x100) plus any compiler adjustment. Decides collisions.
   */
  priority: number;
  lang: Common__Lang;
  profile_id?: Common__ProfileId;
  timing: {
    /**
     * The event whose arrival caused this overlay to be compiled. Must be >= as_of_seq of every cited claim.
     */
    trigger_seq: number;
    /**
     * Match-clock time to show it. Never earlier than the trigger event's own time.
     */
    start_ms: number;
    duration_ms: number;
  };
  /**
   * Provenance. Every overlay that shows a claim cites it; every number from the stats engine cites a snapshot.
   */
  source: {
    /**
     * @maxItems 4
     */
    claim_ids:
      | []
      | [Common__ClaimId]
      | [Common__ClaimId, Common__ClaimId]
      | [Common__ClaimId, Common__ClaimId, Common__ClaimId]
      | [Common__ClaimId, Common__ClaimId, Common__ClaimId, Common__ClaimId];
    snapshot_id?: Common__SnapshotId;
  };
  payload: {};
  latency?: {
    /**
     * Copy of the trigger event's emitted_at.
     */
    event_emitted_at: string;
    /**
     * Wall-clock time the overlay was finished. compiled_at - event_emitted_at is the event-to-overlay latency.
     */
    compiled_at: string;
    stages_ms: {
      interpret: number;
      explain: number;
      verify: number;
      render: number;
    };
  };
};
/**
 * Major 1 only. Minor bumps are additive; patch bumps are docs/clarifications.
 */
export type Common__SchemaVersion = string;
export type Common__OverlayId = string;
export type Common__MatchId = string;
/**
 * BCP-47 subset, e.g. en, sw, sw-KE, fr.
 */
export type Common__Lang = string;
/**
 * Personalization profile id. The profile schema is defined with shared state.
 */
export type Common__ProfileId = string;
export type Common__ClaimId = string;
export type Common__SnapshotId = string;
export type Common__PlayerId = string;
export type Overlay__StatCardOverlay = Overlay__Envelope & {
  kind: 'stat_card';
  payload: Overlay__StatCardPayload;
  source?: {
    claim_ids?: {
      [k: string]: unknown;
    };
  };
};
export type Common__EntityRef =
  | {
      entity_type: 'player';
      entity_id: Common__PlayerId;
    }
  | {
      entity_type: 'team';
      entity_id: Common__TeamId;
    }
  | {
      entity_type: 'match';
      entity_id: Common__MatchId;
    };
export type Common__TeamId = string;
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
export type Common__MetricUnit = 'count' | 'index' | 'km' | 'kmh' | 'm' | 'pct' | 'ratio' | 'xg';
export type Overlay__MomentumBarOverlay = Overlay__Envelope & {
  kind: 'momentum_bar';
  payload: Overlay__MomentumBarPayload;
  source?: {
    claim_ids?: {
      [k: string]: unknown;
    };
  };
};
/**
 * Milliseconds on the continuous match clock (stoppage included, never reset between periods).
 */
export type Common__MatchTimeMs = number;
export type Overlay__PlayerTagOverlay = Overlay__Envelope & {
  kind: 'player_tag';
  payload: Overlay__PlayerTagPayload;
  source?: {
    claim_ids?: {
      [k: string]: unknown;
    };
  };
};

export interface Overlay__LowerThirdPayload {
  kicker: 'key_moment' | 'why_it_matters' | 'milestone' | 'recap';
  /**
   * Must equal the claim's rendering in the overlay's lang (semantic check).
   */
  text: string;
  /**
   * @maxItems 3
   */
  highlight_player_ids?:
    | []
    | [Common__PlayerId]
    | [Common__PlayerId, Common__PlayerId]
    | [Common__PlayerId, Common__PlayerId, Common__PlayerId];
}
export interface Overlay__StatCardPayload {
  /**
   * @minItems 1
   * @maxItems 4
   */
  metrics:
    | [
        {
          claim_id: Common__ClaimId;
          subject: Common__EntityRef;
          metric: Common__MetricId;
          value: number;
          unit: Common__MetricUnit;
        }
      ]
    | [
        {
          claim_id: Common__ClaimId;
          subject: Common__EntityRef;
          metric: Common__MetricId;
          value: number;
          unit: Common__MetricUnit;
        },
        {
          claim_id: Common__ClaimId;
          subject: Common__EntityRef;
          metric: Common__MetricId;
          value: number;
          unit: Common__MetricUnit;
        }
      ]
    | [
        {
          claim_id: Common__ClaimId;
          subject: Common__EntityRef;
          metric: Common__MetricId;
          value: number;
          unit: Common__MetricUnit;
        },
        {
          claim_id: Common__ClaimId;
          subject: Common__EntityRef;
          metric: Common__MetricId;
          value: number;
          unit: Common__MetricUnit;
        },
        {
          claim_id: Common__ClaimId;
          subject: Common__EntityRef;
          metric: Common__MetricId;
          value: number;
          unit: Common__MetricUnit;
        }
      ]
    | [
        {
          claim_id: Common__ClaimId;
          subject: Common__EntityRef;
          metric: Common__MetricId;
          value: number;
          unit: Common__MetricUnit;
        },
        {
          claim_id: Common__ClaimId;
          subject: Common__EntityRef;
          metric: Common__MetricId;
          value: number;
          unit: Common__MetricUnit;
        },
        {
          claim_id: Common__ClaimId;
          subject: Common__EntityRef;
          metric: Common__MetricId;
          value: number;
          unit: Common__MetricUnit;
        },
        {
          claim_id: Common__ClaimId;
          subject: Common__EntityRef;
          metric: Common__MetricId;
          value: number;
          unit: Common__MetricUnit;
        }
      ];
}
export interface Overlay__MomentumBarPayload {
  metric: 'control_index' | 'pressure_index' | 'rhythm_index';
  window: Common__Window;
  /**
   * @minItems 2
   * @maxItems 2
   */
  values: [
    {
      team_id: Common__TeamId;
      value: number;
    },
    {
      team_id: Common__TeamId;
      value: number;
    }
  ];
}
/**
 * Inclusive match-clock window. Semantic rule: from_ms < to_ms.
 */
export interface Common__Window {
  from_ms: Common__MatchTimeMs;
  to_ms: Common__MatchTimeMs;
}
/**
 * The renderer attaches the tag to the player's position in the tracking frames. indicator is null for a plain name tag.
 */
export interface Overlay__PlayerTagPayload {
  player_id: Common__PlayerId;
  indicator: {
    metric: 'speed_kmh' | 'distance_km';
    threshold: number;
    observed: number;
  } | null;
}
