/**
 * Major 1 only. Minor bumps are additive; patch bumps are docs/clarifications.
 */
export type Common__SchemaVersion = string;
export type Common__SnapshotId = string;
export type Common__MatchId = string;
/**
 * Milliseconds on the continuous match clock (stoppage included, never reset between periods).
 */
export type Common__MatchTimeMs = number;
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
 * Deterministic metric values for one window of one match. Anything shown with a stats number cites one by id, and the validator recomputes it from the event stream.
 */
export interface StatsSnapshotV1 {
  schema_version: Common__SchemaVersion;
  snapshot_id: Common__SnapshotId;
  match_id: Common__MatchId;
  /**
   * Only events with seq <= as_of_seq were used.
   */
  as_of_seq: number;
  /**
   * Version of the metric definitions (STATS.md). A formula change bumps this.
   */
  stats_engine_version: string;
  window: Common__Window;
  /**
   * @minItems 1
   * @maxItems 60
   */
  entities: [
    {
      subject: Common__EntityRef;
      /**
       * Only metrics that are defined for this subject and window appear. Allowed subject types per metric: common x-metric-scope.
       */
      metrics: {
        [k: string]: number;
      };
    },
    ...{
      subject: Common__EntityRef;
      /**
       * Only metrics that are defined for this subject and window appear. Allowed subject types per metric: common x-metric-scope.
       */
      metrics: {
        [k: string]: number;
      };
    }[]
  ];
}
/**
 * Match-clock window the metrics cover. Semantic rule: to_ms <= time of the as_of event.
 */
export interface Common__Window {
  from_ms: Common__MatchTimeMs;
  to_ms: Common__MatchTimeMs;
}
