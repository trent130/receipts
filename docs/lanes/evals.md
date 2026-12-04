# Evaluation harness

## Implemented

- All 15 corruption operators with deterministic seeded application.
- Strict hand-label YAML loading, including explicit inapplicable-operator skips.
- Deterministic clean and corrupted set builder with hash-pinned manifests.
- Verifier adapter, split enforcement, per-operator and per-difficulty metrics,
  Wilson intervals, attribution, rewrite accounting, and failure listings.
- Reproducible Markdown reports and best-effort Foundry mirroring.

## Verification

```bash
make accept-evals
```

The acceptance target builds a local fixture set, validates it with the frozen
contract validator, and generates a smoke report against a deterministic verifier.

## Known limitation

The migration operators validate generated entries against the frozen schema and
semantic validator; a mutation is skipped when that validator cannot observe its
declared failure class.
