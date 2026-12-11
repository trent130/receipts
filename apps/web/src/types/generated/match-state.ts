/**
 * Major 1 only. Minor bumps are additive; patch bumps are docs/clarifications.
 */
export type Common__SchemaVersion = string;
export type Common__MatchId = string;
/**
 * Gapless, strictly increasing per match, starting at 1.
 */
export type Common__Seq = number;
export type Common__TeamId = string;
export type Common__ClaimId = string;

/**
 * Materialized view the Recap Editor and personalizer read instead of re-deriving it. Everything in it is derivable and re-checked.
 */
export interface MatchStateV1 {
  schema_version: Common__SchemaVersion;
  match_id: Common__MatchId;
  as_of_seq: Common__Seq;
  status: 'live' | 'half_time' | 'full_time';
  /**
   * @minItems 2
   * @maxItems 2
   */
  score: [
    {
      team_id: Common__TeamId;
      goals: number;
    },
    {
      team_id: Common__TeamId;
      goals: number;
    }
  ];
  /**
   * Whole-match-so-far snapshot: window 0 to the time of the as_of event, same as_of_seq.
   */
  snapshot_id: string;
  /**
   * The verified, non-superseded claims worth recapping, best first: salience descending, ties by claim id. Must be the complete top of that list.
   *
   * @maxItems 12
   */
  key_moments:
    | []
    | [
        {
          claim_id: Common__ClaimId;
          rank: number;
        }
      ]
    | [
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        }
      ]
    | [
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        }
      ]
    | [
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        }
      ]
    | [
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        }
      ]
    | [
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        }
      ]
    | [
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        }
      ]
    | [
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        }
      ]
    | [
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        }
      ]
    | [
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        }
      ]
    | [
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        }
      ]
    | [
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        },
        {
          claim_id: Common__ClaimId;
          rank: number;
        }
      ];
}
