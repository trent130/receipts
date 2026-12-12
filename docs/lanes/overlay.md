# Lane overlay (spec 05: overlay compiler)

## What was built

`services/overlay` compiles verified claims, snapshots, threshold notices and
profiles into a resolved, timed overlay stream for the renderer.

```
src/overlay/
  config.py    every policy number: durations, wait limits, base priorities,
               density floors, tracking thresholds, compile delay, preemption
  models.py    internal candidate/decision/result models; per-profile streams
  triggers.py  claim/snapshot/notice -> OverlayCandidate (four kinds)
  priority.py  salience x100, personal boosts, per-kind base priorities
  resolver.py  slot table, preemption, stale/collision/unverified drops (pure)
  compile.py   candidates -> validated overlay documents, latency stamping
  metrics.py   latency percentiles per kind and tier, /metrics text
  runner.py    consumer-group subscription drain, threshold splitting, publish/store
  cli.py       python -m overlay compile --events E --claims C --verdicts V \
               --snapshots S --profiles P --compiled-at T --out O \
               [--streams-dir D] [--metrics-out M] [--require-reviewed]
```

Guarantees enforced by the code and the frozen contracts:

- every input document is `validate_*`-checked before use, every emitted overlay
  is `validate_overlay`-checked, and the whole stream is `check_overlays`-checked
  with snapshots and profiles;
- fail closed: a claim is only shown when `eligible_claims` accepts it; an
  ineligible claim appears only as a `dropped/unverified` audit record; a
  verified-but-superseded claim is never emitted (the contract has no drop
  reason for it); an unreviewed non-English rendering produces nothing with
  `--require-reviewed`;
- deterministic output: candidates are built in input order with a monotonic id
  counter, snapshot selection uses explicit `(as_of_seq, snapshot_id)` keys, and
  `timing` never depends on the wall clock (only `latency` does);
- as-of discipline: a stat card never cites a snapshot newer than its claim;
- density: overlays below a profile's floor are omitted from that profile's
  stream and counted, never written as dropped (the contract has no reason for
  it);
- collision resolution: per-kind capacities (1/1/1/3), preemption only of a
  started occupant with priority <= the newcomer, otherwise `collision`;
  every candidate gets exactly one decision record.

## Requirement coverage

| Req | Tests |
|---|---|
| 1.1 | `test_runner_drains_validating_subscriptions_publishes_and_stores`, `test_runner_uses_consumer_offsets_and_is_idempotent`, `test_runner_passes_threshold_notices_to_the_compiler` |
| 1.2 | `test_fixture_compile_is_deterministic_and_valid`, `test_compiler_regenerates_the_example_overlays_semantically`, `test_invalid_input_documents_fail_loudly` |
| 1.3 | `test_each_active_profile_gets_its_own_stream`, `test_cli_writes_one_stream_per_profile` |
| 2.1 | `test_lower_third_copies_rendering_and_provenance`, `test_lower_third_kicker_follows_claim_kind`, `test_require_reviewed_omits_unreviewed_non_english_lower_third` |
| 2.2 | `test_stat_card_uses_claim_value_and_registry_unit`, `test_stat_card_value_comes_from_the_claim_not_the_snapshot`, `test_stat_card_never_cites_a_snapshot_newer_than_the_claim` |
| 2.3 | `test_momentum_bar_uses_one_snapshot_index_for_both_teams`, `test_momentum_bar_reads_any_team_index_metric` |
| 2.4 | `test_player_tag_is_discovered_from_frame_and_snapshot`, `test_focus_player_gets_a_plain_name_tag`, `test_threshold_notice_documents_are_consumed`, `test_every_player_tag_indicator_meets_its_threshold`, `test_malformed_threshold_notice_fails_loudly` |
| 3.1 | `test_trigger_seq_and_start_respect_the_compile_delay`, `test_lower_third_trigger_is_the_claim_as_of_seq` |
| 3.2 | `test_stale_candidate_is_dropped_before_collision`, `test_stale_decisions_are_written_with_a_valid_reason`, resolver property stale rule |
| 3.3 | `test_durations_default_per_kind_and_come_from_config` |
| 4.1 | `test_claim_priority_uses_selected_salience_boost_and_cap`, `test_priority_uses_max_salience_of_cited_claims`, `test_favorite_team_and_player_boost_at_most_once`, `test_priority_is_capped_at_100`, `test_favorite_and_focus_do_not_stack`, `test_causal_claim_gets_boost_from_verified_dependency_subject` |
| 4.2 | `test_source_priority_uses_per_kind_base_and_focus_metric`, `test_source_priority_reads_per_kind_base_from_config` |
| 4.3 | `test_density_floor_omits_and_counts_without_dropped_records`, `test_density_floor_is_inclusive`, `test_compile_report_contains_all_four_kinds` |
| 5.1 | `test_player_tag_capacity_allows_three_and_displaces_lowest`, resolver property capacity sweep |
| 5.2 | `test_newer_equal_priority_candidate_preempts_started_occupant`, `test_candidate_with_same_start_cannot_preempt_and_lower_priority_drops`, `test_resolver_uses_newest_low_priority_occupant_as_deterministic_tiebreak`, `test_collision_and_preemption_decisions_are_written` |
| 5.3 | `test_collision_and_preemption_decisions_are_written`, resolver property one-decision-per-candidate |
| 6.1 | `test_unverified_claim_only_appears_as_dropped`, `test_unverified_metric_claim_only_appears_as_dropped`, `test_ineligible_candidate_drops_unverified_even_when_stale`, `test_rejected_claim_never_appears_as_shown`, `test_verified_but_superseded_claim_is_never_emitted` |
| 6.2 | `test_fixture_compile_is_deterministic_and_valid` (metric zero), `test_count_shown_ineligible_detects_unverified_and_superseded`, `test_rejected_claim_never_appears_as_shown` |
| 7.1 | `test_latency_is_stamped_from_the_trigger_event`, `test_latency_stages_are_measured_when_not_injected` |
| 7.2 | `test_latency_percentiles_are_per_kind_and_tier`, `test_latency_aggregates_per_kind_and_tier`, `test_metrics_http_response_is_scrapeable_and_404_safe`, `test_runner_exposes_a_scrapeable_metrics_endpoint` |
| 8.1 | `test_fixture_compile_is_deterministic_and_valid`, `test_resolver_is_deterministic_and_input_order_independent`, `test_runner_output_is_deterministic_with_a_fixed_clock`, `make accept-overlay` determinism comparison |
| task 8 | `make accept-overlay` |

## Running it

```
make accept-overlay     # compile + determinism + validate.py --overlays + lane suite + ruff
make contracts          # frozen contract suite (265 cases)
```

Baseline on the demo fixture (`contracts/examples/valid`, match `ngt-ald-demo01`):
85 lane tests pass (including the independent reviewer's tests under
`tests/review/`), the compiler emits 8 valid overlays across both profiles
(all four kinds), and 265 contract tests pass.

## Lane review round 1

The independent lane review returned CHANGES_REQUESTED (1 blocker, 2 majors,
8 minors). Fixed in `fix(overlay): lane review round 1`:

- **F1 (blocker)**: a derived speed notice now triggers at
  `max(frame_seq, snapshot.as_of_seq)` and is skipped when that trigger is a frame
  whose speed differs from the indicator, so a tag never cites a snapshot newer
  than its trigger.
- **F2 (major)**: the runner keeps the drained history and recompiles the whole
  stream each batch; overlay ids are content derived (`overlay_id_for`), so a
  recompile reproduces every emitted id and only new content is published.
- **F3 (major)**: `compile_overlays(now_ms=...)` implements the design's
  `max(trigger + compile delay, now)`; the runner passes the current match clock,
  which makes `stale` reachable in live operation.
- **F4/F5**: the misnamed resolver stale test now exercises stale, and a
  boundary test pins that a candidate exactly at the wait limit is scheduled.
- **F9**: the import smoke test was restored.
- **F10**: `/metrics` now reports `overlay_shown_unverified_claims_total`.
- **F11**: the event stream is checked with `check_event_stream` and events are
  indexed by `seq` instead of `trigger_seq - 1`.

## Lane review round 2

The re-review reopened F2 as a blocker and raised F12 (major) and F13 (minor).
Fixed in `fix(overlay): lane review round 2`:

- **F2 (reopened blocker)**: the runner now separates its two sinks. The bus is
  the live channel and receives an overlay once, on first content identity. The
  append-only store receives an overlay only when the resolved timeline has
  quiesced (match clock past every effective end), because a stored record can
  never be retracted: storing a running timeline froze decisions a later batch
  could still change (preemption) or invalidate (rewrite). Lane tests validate
  the accumulated store with `check_overlays` after each batch.
- **F12 (major)**: `now_ms` is now a live-mode option (`OverlayRunner(live=True)`),
  not applied to batch replay. Replay shows overlays (asserted); live mode drops
  overlays that missed their wait limit as stale (asserted).
- **F13 (minor)**: documented below - a speed tag whose snapshot as-of frame
  disagrees with the indicator is skipped rather than emitted invalid.

## Known gaps and decisions

- Stat cards always carry one metric. The schema allows one to four; grouping
  several metric claims that share a trigger and snapshot is not implemented
  (review F6, declared limitation).
- `stages_ms` is span-measured for `interpret` and `render`; `explain` and
  `verify` ran upstream (agents/verifier) and are 0 when no upstream spans are
  supplied. The schema allows 0 (review F7, documented limitation).
- `start_ms` uses the configured compile-delay budget (default 100 ms) plus the
  current match clock when the runner supplies `now_ms`; the wall-clock latency
  is reported separately in `latency`.
- Threshold notices have no contract schema; the stats runner's shape is validated
  when they are read from the `notices` topic, and a malformed notice is dead-lettered.
- Verdicts carry no arrival seq, so eligibility cannot model when a verdict
  became available (CROSS-LANE, verifier).
- Per-profile stream files are renderer views of the globally resolved stream.
  Slot capacities are resolved across the whole stream because spec 09 validates
  the combined overlay set; the per-profile views are therefore not validated as
  standalone streams (review F8, documented limitation).
- The runner's audit store lags the live bus until the timeline quiesces; that is
  the price of an append-only store that can never retract a record. A rewrite or
  backdated claim arriving after a record was stored can still leave the stored
  stream superseded - append-only stores cannot express retraction. The bus is a
  live view, not a finalized stream: it may transiently fail `check_overlays` (for
  example after a multi-batch preemption, because an already-published victim is
  not republished), while the store stream is the contract-valid audit record.
- A speed threshold tag is skipped when the cited snapshot's as-of event is a
  tracking frame whose speed differs from the indicator: the trigger may not
  precede the snapshot and the contract's frame check would fail, so no tag
  exists that keeps both the snapshot provenance and a truthful trigger (a tag at
  the matching frame without `snapshot_id` would drop provenance). The tag is
  skipped fail-closed (review F13/F15, documented loss).
