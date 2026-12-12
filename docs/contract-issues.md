# Contract and cross-lane issues

`contracts/` is frozen. This file records what looks wrong in it and what did not line
up between merged lanes, with the owner, the impact and how each item was resolved or
mitigated. No frozen contract is changed here; lane fixes are listed with their commits.

## Frozen contract issues

### FC-1 `check_event_stream` accepts duplicate team ids

`validate_event` rejects a metadata event whose `teams` array repeats a team (the
schema's `uniqueItems`), but the semantic checker on its own accepts it, and so does
`check_event_stream`. A caller that trusts only the semantic layer can build a
`team_id -> team` map that silently drops one entry and mislabels players.

Owner: contracts (frozen). Reproduce:

```bash
python - <<'EOF'
import copy, json, validate
events = [json.loads(l) for l in open("contracts/examples/valid/match_stream.jsonl")]
events[0]["payload"]["teams"].append(copy.deepcopy(events[0]["payload"]["teams"][0]))
print(validate.check_event_stream(events))   # [] - duplicate accepted
print(validate.validate_all(events)[:1])      # schema layer does complain
EOF
```

Impact: low for the demo (the generator never emits duplicates), but a consumer must
keep the schema check at the boundary. `scripts/check_run.py` validates every document
with `validate_event` before the semantic pass, so the run is protected.

Status: still a frozen-contract issue - it cannot be fixed in `contracts/` from a
lane. Local mitigation (06b9f27): `scripts/check_run.py` now also enforces the
invariant the contract omits (`duplicate_team_errors`): a `match_metadata` event must
name distinct `team_id`s with exactly one `home` and one `away` side, reported with
the match and seq. A run with a repeated team fails the check; the generator never
produces one.

### FC-2 NaN and Infinity are accepted in numeric payloads

The JSON-Schema layer (Python `jsonschema`) treats `float("nan")` as a valid
`type: number`, and a `maximum` never fails for NaN because every comparison with NaN
is false. Infinity passes wherever the field has no upper bound (for example a
snapshot metric value or a claim assertion `value`). A shot with `xg: NaN` and a
snapshot with an infinite metric both pass `validate_event` / `validate_snapshot` and
`validate_all`.

Owner: contracts (frozen). Reproduce:

```bash
python - <<'EOF'
import copy, json, validate
events = [json.loads(l) for l in open("contracts/examples/valid/match_stream.jsonl")]
for event in events:
    if event["type"] == "shot":
        event["payload"]["xg"] = float("nan")
print("event NaN:", validate.validate_event([e for e in events if e["type"] == "shot"][0]))
snap = json.load(open("contracts/examples/valid/snapshots.json"))
snap[0]["entities"][0]["metrics"]["possession_pct"] = float("inf")
print("snapshot inf:", validate.validate_snapshot(snap[0]))
EOF
```

Impact: a non-finite number can reach a stored document and later break JSON encoding
(`allow_nan=False`) or arithmetic downstream.

Status: still a frozen-contract issue - `contracts/` is read-only, so the validator
cannot be tightened from a lane. Local mitigation (cce31d2): `receipts_common.jsonio`
is the shared strict reader (`loads`/`load_file` with a `parse_constant` that raises
`ValueError` for `NaN`, `Infinity` and `-Infinity`), used at the document-ingest
points of the services and scripts (bus payloads, LLM responses and cassettes,
generator config, stats stream, verifier CLI, agents, overlay CLI, evals, API
fixtures and the demo/report/check scripts). Document writes at those boundaries
keep `allow_nan=False`, so a non-finite document now fails loudly on the way in and
on the way out instead of being stored.

## Cross-lane issues found while integrating

Each entry: what broke, who owns the fix, and the final design (or, for an open item,
what remains).

### C1 Verifier builds an invalid verdict for one comparison check (owner: verifier) - FIXED in 3b9abc5

`Verifier.check` returned a verdict whose `checks[].observed` was a list
(`[2.0, 1.0]`) for `metric_comparison`; the verdict schema allows only a string,
number, boolean or null there, so the Verifier raised
`RuntimeError: verifier built an invalid verdict`. Seen on the first lead-change claim
(`cl_0000005`) of the demo cut.

Fixed: a two-sided check reports `observed` as the compact string `"2.0 vs 1.0"` -
the only schema-valid form that keeps both sides - while the raw pair stays internal
for rendering-number authorisation. The 20-minute demo now has zero abandoned claims
and zero pending work items.

### C2 Overlay reads a notice's indicator name as a snapshot metric (owner: overlay, stats) - FIXED in f0c993c

`overlay.triggers.notices_from_documents` took `document["metric"]` (the indicator
name, e.g. `speed_kmh`) and looked it up in the snapshot's `metrics` (which holds
`top_speed_kmh`). The stats runner publishes both fields, but the overlay consumer only
checked the first, so any speed notice made `compile_overlays` raise
`ValueError: threshold snapshot has no 'speed_kmh' metric`.

Fixed: the consumer prefers `snapshot_metric`, maps an older indicator-only notice
through the metric registry and falls back to the snapshot for an unknown indicator.
Threshold notices now travel on their own `notices` topic (C7), so nothing has to be
filtered out of `snapshots`.

### C3 Generated events carry no `emitted_at` until they are streamed (owner: generator, overlay) - FIXED in 6d88612

`generator generate` writes events without `emitted_at` (the field is optional), and
the overlay compiler read `trigger["emitted_at"]` unconditionally to stamp latency.
Feeding a generated file straight to the overlay compiler raised `KeyError`.

Fixed: the compiler tolerates a missing `emitted_at` by omitting the latency block
(the overlay schema requires `event_emitted_at` whenever `latency` exists) and
recording no aggregate latency rather than fabricating one.

### C4 The agents pipeline's state/recap step needs a whole-match snapshot (owner: agents, stats) - FIXED in 9e1c97a

`AgentPipeline.run(build_recap=True)` calls `build_match_state`, which raises unless a
whole-match snapshot exists at `as_of_seq`. The stats runner only emits standing
snapshots on its schedule and at period boundaries, so a mid-match cut has none.

Fixed: `StatsService.whole_match_snapshot(match_id, as_of_seq)` computes and validates
the whole-match snapshot at any as-of point (dedupe keeps the id stable), and
`build_match_state` accepts an injected `whole_match_snapshot` provider. The demo wires
the stats service, so the 20-minute cut builds and exports match state; a period
boundary still reuses the snapshot already on the stream. Without a provider the build
still fails closed, and a provider document is schema-checked, must match the requested
`as_of_seq` and window, and is recomputed against the stream by `check_snapshots`.
The regressions live in `services/agents/tests/test_recap.py`:
`test_provider_snapshot_for_another_as_of_is_rejected` (line 171),
`test_provider_snapshot_with_the_wrong_window_is_rejected` and
`test_provider_snapshot_that_fails_the_snapshot_validator_is_rejected` (an
inconsistent metric).

### C5 The API serves validated fixtures, not a live bus (owner: web/api) - FIXED (endpoint) in 9b392e1

`services/api` loads a fixture directory and serves it; it did not host a bus or store
and had no `/demo/start` endpoint. `scripts/demo.py` therefore serves the frozen
example world (`contracts/examples/valid`) for the web replay while the integration
run is validated separately by `check_run`. The web app's default `VITE_API_BASE`
(`http://127.0.0.1:8000`) and `VITE_MATCH_ID` (`ngt-ald-demo01`) match that fixture.

Fixed (endpoint): the API now has the demo lifecycle the CD smoke test posts:
`POST /demo/start` (validated `match_id`, `minutes`, `speed`; idempotent for an
identical request, `409` for a different one while a session exists), `POST /demo/stop`
and `GET /demo/session`. Starting a session drives the same validated replay clock as
`/replay`; it does not bypass the fail-closed views, and `/healthz` and `/metrics`
keep working (the metrics are seeded from the validated fixture run).

Fixture mode remains the supported local path, deliberately: the API is a read-only
view of one fully validated run (the exporter writes JSONL per topic and
`scripts/check_run.py` re-validates it independently), and the web replay needs that
audit trail, not a bus. Hosting the pipeline inside the API would duplicate the
integration orchestration and let a view serve documents that no validator has
checked. The deployed smoke test therefore starts the fixture replay and asserts the
per-topic counters - it proves the replay clock and counters, not the live pipeline;
the Event Hubs path remains unexercised in fixture mode and is the Azure deployment's
job, not this fixture server's.

### C6 Rules-template xG numerals are unsupported by the Verifier's numeric pre-pass (owner: agents, verifier) - FIXED in dd60f7d

The goal and high-xG templates render the shot's xG (`0.07`, `0.27`), but the merged
Verifier's rendering pre-pass only authorised numbers from the assertion, recomputed
values, roster shirt numbers, evidence times and windows - not arbitrary event payload
values. Four rules claims on the demo cut were rejected for `rendering_adds_detail`
and ended abandoned after the template fallback.

Fixed: a numeral is authorised only if it appears verbatim, at written precision, in
the payload of an explicitly cited `event` evidence entry. `seq_range` evidence does
not open the gate, and an invented number is still rejected. The goal and high-xG
templates now verify, and the demo has no abandoned claims.

### C7 Threshold notices still travel on `snapshots` (owner: stats, overlay, azure) - FIXED in a7730bf

`receipts_common.bus` reserves a `notices` topic, but the stats runner published
notices on `snapshots`, the overlay consumer read them from there, and the Event Hubs
deployment had no notices hub.

Fixed end to end: the stats runner publishes threshold notices on `notices` (only when
a threshold config is explicit or the bus is single-match; a raw multi-match runner
still suppresses the schema-less convention). The overlay runner subscribes to
`notices`, validates the internal notice shape and dead-letters a malformed one, and
no longer has to filter notices out of `snapshots`. `infra/messaging.bicep` provisions
the `notices` hub with an `overlay` consumer group, and `check_bicep.py` requires it.
The demo's notice-filtering bus wrapper was removed.

### C8 Margin check was exclusive while the rules set the exact margin (owner: verifier, agents/rules) - FIXED in aa5cd72

The rules templates set `margin_min` to the exact goal margin for a lead-change claim,
but the Verifier compared with a strict `left > right + margin`, so a lead of exactly
the margin could never pass: `cl_0000005` was rejected on the demo cut.

Fixed with directional inclusive semantics: `greater` is `left - right >= margin`,
`less` is `right - left >= margin`, and `roughly_equal` stays `abs(left - right) <=
margin`. The agents stub was aligned with the same rule. This changed shared check
semantics, so the existing verdict-contract test that pinned the old exclusive bound
was updated to use `margin_min=2` and still exercises the failure path.

Pinned by `services/verifier/tests/test_evidence_numeric.py::test_comparison_margin_is_an_inclusive_directional_bound`:
for both `greater` and `less`, exact margin passes, margin minus one fails, and a
wrong-direction lead fails; `roughly_equal` has exact and over-bound cases. The only
`roughly_equal` producer (period-level rules) sends integer goal counts with margin 0,
so its exact-equality comparison is not float-fragile.

## What was not a problem

- `contracts/` was not modified by any integration work: `git diff origin/main --
  contracts/` and `git diff 2b64c49 -- contracts/` are both empty, and `make
  contracts` is green (265 cases).
- Every document the demo produced passed its schema validator and
  `validate.validate_all` with all semantic checks (see `make accept-integration`).
