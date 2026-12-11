/**
 * Atomic, machine-checkable assertion with its evidence. Immutable once emitted, except that renderings may be appended (translations). A rewrite is a new claim with `supersedes`.
 */
export type ClaimWithEvidenceV1 = {
  schema_version: Common__SchemaVersion;
  claim_id: Common__ClaimId;
  match_id: Common__MatchId;
  /**
   * Latest event seq this claim may depend on. Anything newer is a future leak.
   */
  as_of_seq: number;
  produced_by: {
    agent: 'analyst' | 'narrator' | 'recap_editor';
    run_id: string;
    agent_version: string;
  };
  assertion:
    Claim__EventOccurred | Claim__MetricValue | Claim__MetricComparison | Claim__MetricTrend | Claim__CausalExplanation;
  /**
   * @maxItems 12
   */
  evidence:
    | []
    | [Claim__EvidenceRef]
    | [Claim__EvidenceRef, Claim__EvidenceRef]
    | [Claim__EvidenceRef, Claim__EvidenceRef, Claim__EvidenceRef]
    | [Claim__EvidenceRef, Claim__EvidenceRef, Claim__EvidenceRef, Claim__EvidenceRef]
    | [Claim__EvidenceRef, Claim__EvidenceRef, Claim__EvidenceRef, Claim__EvidenceRef, Claim__EvidenceRef]
    | [
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef
      ]
    | [
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef
      ]
    | [
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef
      ]
    | [
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef
      ]
    | [
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef
      ]
    | [
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef
      ]
    | [
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef,
        Claim__EvidenceRef
      ];
  /**
   * @maxItems 2
   */
  depends_on: [] | [Common__ClaimId] | [Common__ClaimId, Common__ClaimId];
  /**
   * @minItems 1
   * @maxItems 12
   */
  renderings:
    | [Claim__Rendering]
    | [Claim__Rendering, Claim__Rendering]
    | [Claim__Rendering, Claim__Rendering, Claim__Rendering]
    | [Claim__Rendering, Claim__Rendering, Claim__Rendering, Claim__Rendering]
    | [Claim__Rendering, Claim__Rendering, Claim__Rendering, Claim__Rendering, Claim__Rendering]
    | [Claim__Rendering, Claim__Rendering, Claim__Rendering, Claim__Rendering, Claim__Rendering, Claim__Rendering]
    | [
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering
      ]
    | [
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering
      ]
    | [
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering
      ]
    | [
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering
      ]
    | [
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering
      ]
    | [
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering,
        Claim__Rendering
      ];
  /**
   * How much this deserves screen time. Read by the overlay compiler and personalizer.
   */
  salience: number;
  supersedes?: Common__ClaimId;
};
/**
 * Major 1 only. Minor bumps are additive; patch bumps are docs/clarifications.
 */
export type Common__SchemaVersion = string;
export type Common__ClaimId = string;
export type Common__MatchId = string;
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
export type Common__PlayerId = string;
export type Common__TeamId = string;
/**
 * Milliseconds on the continuous match clock (stoppage included, never reset between periods).
 */
export type Common__MatchTimeMs = number;
export type Claim__MetricValue = {
  kind: 'metric_value';
  subject: Common__EntityRef;
  metric: Common__MetricId;
  window: Common__Window;
  op: 'eq' | 'approx' | 'gt' | 'gte' | 'lt' | 'lte';
  value: number;
  tolerance?: number;
};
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
export type Claim__EvidenceRef =
  | {
      kind: 'event';
      event_id: Common__EventId;
      role?: 'primary' | 'context';
    }
  | {
      kind: 'seq_range';
      from_seq: Common__Seq;
      to_seq: Common__Seq;
      role?: 'primary' | 'context';
    }
  | {
      kind: 'metric_snapshot';
      snapshot_id: Common__SnapshotId;
      as_of_seq: Common__Seq;
      role?: 'primary' | 'context';
    };
/**
 * 'ev_' + seq zero-padded to 7 digits. Enforced by the semantic check, not by the schema.
 */
export type Common__EventId = string;
/**
 * Gapless, strictly increasing per match, starting at 1.
 */
export type Common__Seq = number;
export type Common__SnapshotId = string;
/**
 * BCP-47 subset, e.g. en, sw, sw-KE, fr.
 */
export type Common__Lang = string;

export interface Claim__EventOccurred {
  kind: 'event_occurred';
  event_type: 'pass' | 'shot' | 'tackle' | 'possession_change' | 'pressure' | 'foul' | 'card' | 'substitution';
  subject?: Common__EntityRef;
  window: Common__Window;
  /**
   * Payload fields the event must match, e.g. {"forced_turnover": true}.
   */
  attributes?: {
    [k: string]: string | number | boolean;
  };
}
/**
 * Inclusive match-clock window. Semantic rule: from_ms < to_ms.
 */
export interface Common__Window {
  from_ms: Common__MatchTimeMs;
  to_ms: Common__MatchTimeMs;
}
export interface Claim__MetricComparison {
  kind: 'metric_comparison';
  metric: Common__MetricId;
  window: Common__Window;
  left: Common__EntityRef;
  right: Common__EntityRef;
  relation: 'greater' | 'less' | 'roughly_equal';
  margin_min?: number;
}
export interface Claim__MetricTrend {
  kind: 'metric_trend';
  subject: Common__EntityRef;
  metric: Common__MetricId;
  baseline_window: Common__Window;
  comparison_window: Common__Window;
  direction: 'increase' | 'decrease' | 'stable';
  min_relative_change?: number;
}
/**
 * A causal story is never free text: it is a link between two other claims that must each verify, with the cause ending no later than the effect.
 */
export interface Claim__CausalExplanation {
  kind: 'causal_explanation';
  cause_claim_id: Common__ClaimId;
  effect_claim_id: Common__ClaimId;
  mechanism: string;
}
export interface Claim__Rendering {
  lang: Common__Lang;
  text: string;
  origin: 'authored' | 'translated';
  human_reviewed: boolean;
}
