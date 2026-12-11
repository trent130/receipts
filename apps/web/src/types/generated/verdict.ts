/**
 * Verifier output for one attempt on one claim. Append-only audit record.
 */
export type VerifierVerdictV1 = {
  schema_version: Common__SchemaVersion;
  verdict_id: Common__VerdictId;
  claim_id: Common__ClaimId;
  match_id: Common__MatchId;
  /**
   * Position in the rewrite loop for this claim lineage (1 = first check).
   */
  attempt: number;
  verifier: {
    version: string;
    stats_engine_version: string;
    judge_deployment: string | null;
  };
  status: 'verified' | 'rejected';
  /**
   * @minItems 1
   * @maxItems 16
   */
  checks:
    | [
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        }
      ]
    | [
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        }
      ]
    | [
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        }
      ]
    | [
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        }
      ]
    | [
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        }
      ]
    | [
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        }
      ]
    | [
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        }
      ]
    | [
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        }
      ]
    | [
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        }
      ]
    | [
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        }
      ]
    | [
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        }
      ]
    | [
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        }
      ]
    | [
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        }
      ]
    | [
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        }
      ]
    | [
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        }
      ]
    | [
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        },
        {
          check: Common__CheckId;
          status: 'pass' | 'fail' | 'skipped';
          lang?: Common__Lang;
          expected?: string | number | boolean | null;
          observed?: string | number | boolean | null;
          detail?: string;
        }
      ];
  failure_codes: Common__FailureCode[];
  rewrite_hint?: string;
  latency_ms: number;
};
/**
 * Major 1 only. Minor bumps are additive; patch bumps are docs/clarifications.
 */
export type Common__SchemaVersion = string;
export type Common__VerdictId = string;
export type Common__ClaimId = string;
export type Common__MatchId = string;
export type Common__CheckId =
  | 'evidence_resolves'
  | 'evidence_within_as_of'
  | 'evidence_supports_assertion'
  | 'assertion_numeric_match'
  | 'rendering_entails_assertion'
  | 'causal_precedence'
  | 'causal_plausibility'
  | 'translation_fidelity';
/**
 * BCP-47 subset, e.g. en, sw, sw-KE, fr.
 */
export type Common__Lang = string;
/**
 * Shared by Verifier verdicts and eval labels so that expected and observed failures use one vocabulary. missing_evidence = cited evidence exists but does not include the events the assertion needs. evidence_irrelevant = cited evidence is about something else. schema_invalid is raised before any check runs and never appears in eval labels.
 */
export type Common__FailureCode =
  | 'schema_invalid'
  | 'missing_evidence'
  | 'evidence_not_found'
  | 'evidence_irrelevant'
  | 'future_leak'
  | 'wrong_player'
  | 'wrong_team'
  | 'wrong_time_window'
  | 'wrong_value'
  | 'wrong_comparison'
  | 'wrong_trend_direction'
  | 'unsupported_causal'
  | 'causal_order_violation'
  | 'rendering_adds_detail'
  | 'rendering_contradicts'
  | 'translation_drift';
