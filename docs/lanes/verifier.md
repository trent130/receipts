# Verifier (lane 03)

## Implemented

- Validated, append-only verdicts with lineage attempts, idempotent reuse of an existing
  verdict, store append and `verdicts` publication.
- Evidence checks: resolution (event refs, seq ranges, snapshot as-of), as-of enforcement
  (evidence and window ends), support by assertion kind with the attribution precedence
  (`wrong_player` > `wrong_team` > `wrong_time_window` > `wrong_value` > `missing_evidence`).
- Numeric recomputation through the frozen `stats_ref` for `metric_value`,
  `metric_comparison` and `metric_trend`, including undefined metrics.
- Pattern-first causality: forced turnover, turnover to chance, pass to shot, with team and
  possession-spell continuity. Causal claims verify their dependencies first and require
  `depends_on` to equal cause/effect with a latest `verified` verdict.
- Rendering numeric pre-pass: numerals and shirt numbers against the assertion, recomputed
  values, evidence times and the roster; extra detail vs contradiction classification.
- Rewrite hints from deterministic templates per failure code, with a specific detail from a
  failed check when one exists. Model reasons are stored as check details, never as hints.
- Judge boundary with structured output through the cassette-capable client, using the
  separate `judge` deployment. A judge that is unavailable, times out or returns invalid
  structured output leaves the claim pending (no verdict).
- Translation fidelity: deterministic numeral and roster-name comparison for each non-English
  rendering, then the judge meaning check. `human_reviewed` is never set by the verifier.
- CLI: `python -m verifier check|eval|bench`.
- `make accept-verifier`: ruff, unit tests, a real `check` run whose verdicts are validated by
  `contracts/validate.py --verdicts`, the eval-set run with the quality gates, and
  `validate.py --eval`.

## Verification

```bash
make contracts          # 265 passed
make accept-verifier    # 64 unit tests, 5/5 verdicts validated, eval gates
```

Measured on 2026-12-11:

| Target | Measured | Command |
|---|---|---|
| deterministic median latency < 150 ms | 1.21 ms | `python -m verifier bench --events contracts/examples/valid/match_stream.jsonl --claims contracts/examples/valid/claims.json --snapshots contracts/examples/valid/snapshots.json --claim-id cl_0000002` |
| judged median latency < 3 s | 4.27 ms (fixture judge) | `pytest -q services/verifier/tests/test_latency.py` |
| deterministic catch rate = 100% (6.1) | 1.0 on the example set | `make accept-verifier` |
| clean false-reject rate = 0% (6.2) | 0.0 on the example set | `make accept-verifier` |
| judge-class results (6.3) | 2/2 caught with the fixture judge, 1/2 without a judge | `pytest -q services/verifier/tests/test_eval.py` |

Without a judge, the two wording labels (`rendering_adds_detail`) are the expected misses;
the numeral drift label is still caught deterministically. These are fixture numbers, not
published model quality.

## Known gaps

- **Full eval set (task 9, requirement 6.3).** Only the 14-label example set exists on this
  branch; the dev/test splits come from the spec 06 evals harness. Re-run and record the full
  numbers after the evals lane lands. Recorded as a cross-lane need in `.agent/QUESTIONS.md`.
- **Judge temperature (requirement 3.2).** The shared `LLMClient` has no temperature
  parameter; temperature 0 is a deployment/provider setting until the foundation adds one.
  The verifier uses the separate `judge` role/deployment.
- The event contract has no `possession_id`; "same possession spell" is approximated by team
  continuity plus no possession change between the pattern endpoints.
- Judge cassettes in tests are recorded from a deterministic fixture provider, so they prove
  the replay path, not model quality.
