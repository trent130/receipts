# Verifier

## Implemented

- Validated append-only verdicts with lineage attempts and idempotent reuse.
- Evidence resolution, as-of enforcement, attribution precedence, and numeric
  recomputation through the frozen `stats_ref`.
- Pattern-first causal checks for forced turnover, turnover-to-chance, and
  pass-to-shot, including dependency waiting in the bus runner.
- Deterministic rendering number pre-pass and translation numeral comparison.
- Structured judge boundary; unavailable judge returns no verdict.
- Example eval-set gates for deterministic catch rate and clean false rejects.

## Verification

```bash
make accept-verifier
make contracts
```

## Notes

- The judge is only called after deterministic checks pass.
- Translation fidelity checks are deterministic on numbers and names before the
  optional meaning judge.
- The lane does not set `human_reviewed`; that remains a human review action.
