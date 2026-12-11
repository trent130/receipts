/**
 * Major 1 only. Minor bumps are additive; patch bumps are docs/clarifications.
 */
export type Common__SchemaVersion = string;
export type Common__EvalSetId = string;
export type Common__MatchId = string;

/**
 * Pins an eval set to exact bytes so a published Verifier number can be reproduced.
 */
export interface EvalSetManifestV1 {
  schema_version: Common__SchemaVersion;
  set_id: Common__EvalSetId;
  /**
   * Bump whenever labels or streams change. Published numbers always name the set_version.
   */
  set_version: string;
  /**
   * JSONL of eval labels, relative to this manifest.
   */
  labels_file: string;
  labels_sha256: string;
  label_count: number;
  /**
   * @minItems 1
   */
  streams: [
    {
      match_id: Common__MatchId;
      /**
       * Event stream JSONL, relative to this manifest.
       */
      file: string;
      sha256: string;
      event_count: number;
    },
    ...{
      match_id: Common__MatchId;
      /**
       * Event stream JSONL, relative to this manifest.
       */
      file: string;
      sha256: string;
      event_count: number;
    }[]
  ];
}
