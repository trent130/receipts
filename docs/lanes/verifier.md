# Verifier (lane 03)

## Implemented

- Validated, append-only verdicts with lineage attempts (capped at the contract's attempt 10),
  idempotent reuse of an existing verdict, store append and `verdicts` publication.
- Evidence checks: resolution (event refs, seq ranges, snapshot as-of), as-of enforcement
  (evidence and window ends), support by assertion kind with the attribution precedence
  (`wrong_player` > `wrong_team` > `wrong_time_window` > `wrong_value` > `missing_evidence`).
  `seq_range` evidence is expanded into its events for support and causal checks. `role` is
  optional in the contract: absent evidence is treated as context (fail closed), never primary.
- Numeric recomputation through the frozen `stats_ref` for `metric_value`,
  `metric_comparison` and `metric_trend`, including undefined metrics.
- Pattern-first causality: forced turnover (same team, <= 10 m, <= 5 s), turnover to chance,
  pass to shot, with team and possession-spell continuity. Causal claims verify their
  dependencies first and require `depends_on` to equal cause/effect with a latest `verified`
  verdict. Nested causal claims (a causal claim cited as a dependency) cannot crash the order
  check: a claim without a match-clock window skips only the window comparison.
- Rendering numeric pre-pass: numerals and shirt numbers against the assertion, recomputed
  values (including comparison/trend values), evidence times, the assertion window and the
  roster; extra detail vs contradiction classification. Second-valued time references must
  match an authorised time or lie inside an authorised window (a causal claim uses its
  dependencies' windows), a decimal numeral that is not a recomputed value is a contradiction,
  and the failure hint names the offending token.
- Rewrite hints from deterministic templates per failure code, with a specific detail from a
  failed check when one exists. Model reasons are stored as check details, never as hints.
- Judge boundary with structured output through the cassette-capable client, using the
  separate `judge` deployment. A judge that is unavailable, times out or returns invalid
  structured output leaves the claim pending (no verdict). `Judge` refuses a judge deployment
  equal to the narrator deployment.
- Translation fidelity: deterministic numeral comparison with locale decimal commas,
  space-grouped thousands and percent-vs-decimal spellings normalised to values, compared
  order-independently, plus roster-name comparison for each non-English rendering, then the
  judge meaning check. `human_reviewed` is never set by the verifier.
- Eval runner validates the manifest, labels/stream hashes and counts through
  `contracts.load_eval_set`, validates each label and its match id against the stream list,
  maps each label to its own match stream, and reports deterministic/clean gates plus
  judge-class counts.
- CLI: `python -m verifier check|eval|bench`; an empty stream or invalid document is a clean
  error. `make accept-verifier` runs ruff, the unit tests, a real `check` whose verdicts are
  validated by `contracts/validate.py --verdicts`, the eval-set gates and `validate.py --eval`.

## Verification

```bash
make contracts          # 265 passed
make accept-verifier    # 104 tests (89 lane + 15 reviewer probes), 5/5 verdicts validated
```

Measured on 2026-12-11 after the lane-review fixes:

| Target | Measured | Command |
|---|---|---|
| deterministic median latency < 150 ms | 1.50 ms | `python -m verifier bench --events contracts/examples/valid/match_stream.jsonl --claims contracts/examples/valid/claims.json --snapshots contracts/examples/valid/snapshots.json --claim-id cl_0000002` |
| judged median latency < 3 s | 4.35 ms (fixture judge) | `pytest -q services/verifier/tests/test_latency.py` |
| deterministic catch rate = 100% (6.1) | 1.0 on the example set | `make accept-verifier` |
| clean false-reject rate = 0% (6.2) | 0.0 on the example set | `make accept-verifier` |
| judge-class results (6.3) | 2/2 caught with the fixture judge, 1/2 without a judge | `pytest -q services/verifier/tests/test_eval.py` |

Without a judge, the two wording labels (`rendering_adds_detail`) are the expected misses;
the numeral drift label is still caught deterministically. These are fixture numbers, not
published model quality.

## Known gaps and documented deviations

- **Full eval set (task 9, requirement 6.3).** Task 9 stays open and parked on the
  evals/integration wiring. Only the 14-label example set exists on this branch; the dev/test
  splits and harness come from spec 06. 6.1/6.2 are green on the example set and judge-class
  results are recorded, but the full numbers must be re-run and recorded after the evals lane
  lands. Recorded as a cross-lane need in `.agent/QUESTIONS.md`.
- **Judge temperature (requirement 3.2).** The shared `LLMClient` has no temperature
  parameter; temperature 0 is a deployment/provider setting until the foundation adds one.
  In-lane guard: the judge refuses to share the narrator's deployment.
- **2.7 wording part.** The deterministic pre-pass covers numerals, shirt numbers and time
  references as `design.md` specifies. Contradictory player/team *wording* is handled by the
  judge check (`rendering_entails_assertion`); translation names are compared deterministically.
- **Check list shape (1.2).** Only applicable checks are listed, because the verdict contract
  caps `checks` at 16 while a claim may carry 12 renderings. When a claim is already rejected,
  the judge part is not run (3.4); the check records the deterministic part's outcome and a
  detail saying the judge was not run, rather than misusing `skipped`.
- **Translation swap blindness (5.1).** Numbers are compared as a multiset: swapping two
  equal-count numbers is not caught without a judge. The judge meaning check covers it when
  configured; the no-judge path is documented as best-effort.
- **Attempt cap (4.2).** An 11th attempt raises `RewriteLimitReached`; the CLI reports it and the
  runner dead-letters the claim for human review instead of crashing.
- The event contract has no `possession_id`; "same possession spell" is approximated by team
  continuity plus no possession change between the pattern endpoints.
- Judge cassettes in tests are recorded from a deterministic fixture provider, so they prove
  the replay path, not model quality.

## Lane review outcome

- 2026-12-11: independent lane review **APPROVE** (round 3, fix commit `4c92694`), after two
  CHANGES_REQUESTED rounds covering F1-F22. The full evidence is in `.agent/REVIEW-lane.md`.
- Residual notes accepted by the reviewer:
  - `"1,000"` is still read as 1.0 (decimal comma) while `"1000"`/`"1 000"` are 1000.0; a comma
    is genuinely ambiguous without knowing the text's language.
  - Translation numbers are compared as a multiset: swapped equal-count numbers are caught by
    the judge meaning check but not deterministically without a judge.
  - F8: temperature 0 must be provided by the shared `LLMClient`; it is a cross-lane item
    tracked in `.agent/QUESTIONS.md`, with the in-lane judge/narrator deployment guard kept.
- Task 9 (full eval set) remains open and parked on the evals/integration wiring; it is not
  ticked in `tasks.md`.
