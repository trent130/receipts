# Evaluation harness

## Implemented

- All 15 corruption operators with deterministic seeded application, explicit
  `Skip` results and a semantic no-op guard (ids and authorship are ignored when
  deciding whether anything changed). Every emitted claim is schema-validated with
  the frozen contract validator.
- Strict hand-label YAML loading (a conservative mapping subset, no YAML tags),
  including the false-positive traps for tolerance boundaries, equal salience and
  the as-of boundary.
- Deterministic clean/corrupted set builder: match-level splits, corrupted labels
  inherit their base's split, hash-pinned manifests and `set_version`. Per-operator
  caps apply per split so dev and test both stay represented.
- Verifier adapter (callable, class or `module.path`, calling convention decided
  once from the signature), split enforcement, version recording,
  per-operator/per-difficulty/overall metrics, Wilson intervals, attribution,
  rewrite accounting and failure listings.
- Rewrite metric: any rewriter callable or `--rewriter module.path`, at most three
  attempts, attempts recorded per label. The real Narrator is not in this worktree
  (the agents lane is a stub), so the accounting is tested with a scripted rewriter.
- Reproducible Markdown reports for one or both splits, with
  deterministic-class versus judge-class operator sections, and best-effort
  Foundry mirroring with a code-based evaluator that never changes a local number.
- Test-split freeze discipline: `evals freeze` writes `FROZEN.json`; a test-split
  run refuses an in-place change unless `set_version` is bumped (requirement 6.1).
- Attribution audit: `evals audit` compares every generated corrupted label's
  expected codes with what the frozen deterministic layer actually reports, in both
  directions (missing and unexpected future leak / causal order / evidence id).

## Verification

```bash
make accept-evals
make contracts
```

`make accept-evals` runs the lane tests (including the independent review tests in
`services/evals/tests/review/`), builds a fixture set (1040 labels), validates it with
the frozen contract validator, audits its attribution against the deterministic layer,
freezes it, runs the test split against the deterministic fake Verifier, and generates
a smoke report with rewrite accounting. `make contracts` is the 265-case frozen
contract suite.

Measured on 2026-12-11 after the lane-review fix round: 87 lane tests passed, 265
contract tests passed, eval set `evalset_receipts v0.1.0` with 1040 labels (520 dev /
520 test; 160 clean test and 30 corrupted test labels per applicable operator)
validates with `OK` and passes the attribution audit.

## Acceptance scope

`make accept-evals` is deliberately a smoke-level gate, not the published-number
gate. It builds with `--no-minimums` because the frozen example stream has no
comparison or trend claims, so the minimum-count requirement is enforced by the
pytest scale test (`test_builder_reaches_the_contract_minimums`) rather than by the
CLI fixture. It runs the deterministic fake `ExactVerifier`, so it proves the plumbing
and the report path, not Verifier accuracy. The deterministic-layer attribution check
(`evals audit`) is part of the target so a mislabelled corruption cannot hide behind
a green build. Real catch/false-reject numbers require the Verifier lane.

## Known limitations

- The real Verifier is a stub in this worktree, so `docs/eval-report.md` with
  published Verifier numbers is not committed. `evals run` writes it (default path)
  once the Verifier lane lands and is frozen.
- The real Narrator is a stub, so the rewrite metric runs with a scripted rewriter.
  The harness already accepts the Narrator through `--rewriter`.
- For operators the frozen semantic validator cannot observe (for example
  `reverse_causal_order` on claims whose windows do not overlap), the mutation is
  skipped rather than labelled.
- Lane review residual R1 (adapter dispatch on pathological signatures) is fixed:
  `VerifierAdapter` now decides the call convention by binding the signature, with
  tests for `f(claim, stream, **kwargs)` and `f(claim, events, /, **kwargs)`. The
  independent re-review verdict is APPROVE; tasks 7 (real Narrator) and 9 (real
  Verifier test report) stay parked on the agents/verifier lanes.
