/**
 * Major 1 only. Minor bumps are additive; patch bumps are docs/clarifications.
 */
export type Common__SchemaVersion = string;
export type Common__RecapId = string;
export type Common__MatchId = string;
/**
 * Gapless, strictly increasing per match, starting at 1.
 */
export type Common__Seq = number;
/**
 * BCP-47 subset, e.g. en, sw, sw-KE, fr.
 */
export type Common__Lang = string;
/**
 * Personalization profile id. The profile schema is defined with shared state.
 */
export type Common__ProfileId = string;
export type Common__ClaimId = string;

/**
 * A recap is an ordered selection of verified claims. The Recap Editor chooses and orders; it does not write new facts.
 */
export interface MatchRecapV1 {
  schema_version: Common__SchemaVersion;
  recap_id: Common__RecapId;
  match_id: Common__MatchId;
  kind: 'half_time' | 'full_time';
  as_of_seq: Common__Seq;
  lang: Common__Lang;
  profile_id?: Common__ProfileId;
  /**
   * @minItems 1
   * @maxItems 6
   */
  sections:
    | [
        {
          heading: 'result' | 'turning_point' | 'standout_player' | 'tactical_story' | 'numbers';
          /**
           * @minItems 1
           * @maxItems 4
           */
          claim_ids:
            | [Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId, Common__ClaimId];
          /**
           * The cited claims' renderings in `lang`, joined by single spaces. Nothing else.
           */
          text: string;
        }
      ]
    | [
        {
          heading: 'result' | 'turning_point' | 'standout_player' | 'tactical_story' | 'numbers';
          /**
           * @minItems 1
           * @maxItems 4
           */
          claim_ids:
            | [Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId, Common__ClaimId];
          /**
           * The cited claims' renderings in `lang`, joined by single spaces. Nothing else.
           */
          text: string;
        },
        {
          heading: 'result' | 'turning_point' | 'standout_player' | 'tactical_story' | 'numbers';
          /**
           * @minItems 1
           * @maxItems 4
           */
          claim_ids:
            | [Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId, Common__ClaimId];
          /**
           * The cited claims' renderings in `lang`, joined by single spaces. Nothing else.
           */
          text: string;
        }
      ]
    | [
        {
          heading: 'result' | 'turning_point' | 'standout_player' | 'tactical_story' | 'numbers';
          /**
           * @minItems 1
           * @maxItems 4
           */
          claim_ids:
            | [Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId, Common__ClaimId];
          /**
           * The cited claims' renderings in `lang`, joined by single spaces. Nothing else.
           */
          text: string;
        },
        {
          heading: 'result' | 'turning_point' | 'standout_player' | 'tactical_story' | 'numbers';
          /**
           * @minItems 1
           * @maxItems 4
           */
          claim_ids:
            | [Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId, Common__ClaimId];
          /**
           * The cited claims' renderings in `lang`, joined by single spaces. Nothing else.
           */
          text: string;
        },
        {
          heading: 'result' | 'turning_point' | 'standout_player' | 'tactical_story' | 'numbers';
          /**
           * @minItems 1
           * @maxItems 4
           */
          claim_ids:
            | [Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId, Common__ClaimId];
          /**
           * The cited claims' renderings in `lang`, joined by single spaces. Nothing else.
           */
          text: string;
        }
      ]
    | [
        {
          heading: 'result' | 'turning_point' | 'standout_player' | 'tactical_story' | 'numbers';
          /**
           * @minItems 1
           * @maxItems 4
           */
          claim_ids:
            | [Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId, Common__ClaimId];
          /**
           * The cited claims' renderings in `lang`, joined by single spaces. Nothing else.
           */
          text: string;
        },
        {
          heading: 'result' | 'turning_point' | 'standout_player' | 'tactical_story' | 'numbers';
          /**
           * @minItems 1
           * @maxItems 4
           */
          claim_ids:
            | [Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId, Common__ClaimId];
          /**
           * The cited claims' renderings in `lang`, joined by single spaces. Nothing else.
           */
          text: string;
        },
        {
          heading: 'result' | 'turning_point' | 'standout_player' | 'tactical_story' | 'numbers';
          /**
           * @minItems 1
           * @maxItems 4
           */
          claim_ids:
            | [Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId, Common__ClaimId];
          /**
           * The cited claims' renderings in `lang`, joined by single spaces. Nothing else.
           */
          text: string;
        },
        {
          heading: 'result' | 'turning_point' | 'standout_player' | 'tactical_story' | 'numbers';
          /**
           * @minItems 1
           * @maxItems 4
           */
          claim_ids:
            | [Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId, Common__ClaimId];
          /**
           * The cited claims' renderings in `lang`, joined by single spaces. Nothing else.
           */
          text: string;
        }
      ]
    | [
        {
          heading: 'result' | 'turning_point' | 'standout_player' | 'tactical_story' | 'numbers';
          /**
           * @minItems 1
           * @maxItems 4
           */
          claim_ids:
            | [Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId, Common__ClaimId];
          /**
           * The cited claims' renderings in `lang`, joined by single spaces. Nothing else.
           */
          text: string;
        },
        {
          heading: 'result' | 'turning_point' | 'standout_player' | 'tactical_story' | 'numbers';
          /**
           * @minItems 1
           * @maxItems 4
           */
          claim_ids:
            | [Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId, Common__ClaimId];
          /**
           * The cited claims' renderings in `lang`, joined by single spaces. Nothing else.
           */
          text: string;
        },
        {
          heading: 'result' | 'turning_point' | 'standout_player' | 'tactical_story' | 'numbers';
          /**
           * @minItems 1
           * @maxItems 4
           */
          claim_ids:
            | [Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId, Common__ClaimId];
          /**
           * The cited claims' renderings in `lang`, joined by single spaces. Nothing else.
           */
          text: string;
        },
        {
          heading: 'result' | 'turning_point' | 'standout_player' | 'tactical_story' | 'numbers';
          /**
           * @minItems 1
           * @maxItems 4
           */
          claim_ids:
            | [Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId, Common__ClaimId];
          /**
           * The cited claims' renderings in `lang`, joined by single spaces. Nothing else.
           */
          text: string;
        },
        {
          heading: 'result' | 'turning_point' | 'standout_player' | 'tactical_story' | 'numbers';
          /**
           * @minItems 1
           * @maxItems 4
           */
          claim_ids:
            | [Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId, Common__ClaimId];
          /**
           * The cited claims' renderings in `lang`, joined by single spaces. Nothing else.
           */
          text: string;
        }
      ]
    | [
        {
          heading: 'result' | 'turning_point' | 'standout_player' | 'tactical_story' | 'numbers';
          /**
           * @minItems 1
           * @maxItems 4
           */
          claim_ids:
            | [Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId, Common__ClaimId];
          /**
           * The cited claims' renderings in `lang`, joined by single spaces. Nothing else.
           */
          text: string;
        },
        {
          heading: 'result' | 'turning_point' | 'standout_player' | 'tactical_story' | 'numbers';
          /**
           * @minItems 1
           * @maxItems 4
           */
          claim_ids:
            | [Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId, Common__ClaimId];
          /**
           * The cited claims' renderings in `lang`, joined by single spaces. Nothing else.
           */
          text: string;
        },
        {
          heading: 'result' | 'turning_point' | 'standout_player' | 'tactical_story' | 'numbers';
          /**
           * @minItems 1
           * @maxItems 4
           */
          claim_ids:
            | [Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId, Common__ClaimId];
          /**
           * The cited claims' renderings in `lang`, joined by single spaces. Nothing else.
           */
          text: string;
        },
        {
          heading: 'result' | 'turning_point' | 'standout_player' | 'tactical_story' | 'numbers';
          /**
           * @minItems 1
           * @maxItems 4
           */
          claim_ids:
            | [Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId, Common__ClaimId];
          /**
           * The cited claims' renderings in `lang`, joined by single spaces. Nothing else.
           */
          text: string;
        },
        {
          heading: 'result' | 'turning_point' | 'standout_player' | 'tactical_story' | 'numbers';
          /**
           * @minItems 1
           * @maxItems 4
           */
          claim_ids:
            | [Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId, Common__ClaimId];
          /**
           * The cited claims' renderings in `lang`, joined by single spaces. Nothing else.
           */
          text: string;
        },
        {
          heading: 'result' | 'turning_point' | 'standout_player' | 'tactical_story' | 'numbers';
          /**
           * @minItems 1
           * @maxItems 4
           */
          claim_ids:
            | [Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId]
            | [Common__ClaimId, Common__ClaimId, Common__ClaimId, Common__ClaimId];
          /**
           * The cited claims' renderings in `lang`, joined by single spaces. Nothing else.
           */
          text: string;
        }
      ];
}
