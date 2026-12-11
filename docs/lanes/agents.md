# Lane report: agents (spec 04, agent pipeline)

## What was built

`services/agents` is the model half of Interpret/Explain and the whole multi-agent
pipeline. All coordination is through the `Store` and the `EventBus`; every document
crossing a boundary is validated with the frozen contracts.

| Module | Role |
|---|---|
| `rules.py`, `templates.py` | Rules Analyst: deterministic goal, high-xG, lead-change, period-summary and threshold claims with reviewed sw/fr templates, no model call |
| `analyst.py` | Insight Analyst tools (`get_snapshot`, `list_events`, `causal_pattern_matches`, `propose_claim`) plus the LLM tool loop that feeds schema errors back |
| `narrator.py` | English rendering only; code keeps assertion, evidence, dependencies and identity |
| `verifier.py` | `Verifier` protocol, `ContractVerifier` deterministic stand-in (spec 03 design), fixture stubs |
| `workflow.py` | Explicit handoff graph, lineage/rewrite loop, attempt limits, template fallback, abandonment, idempotent writes, restarts, concurrent lineages, breaker and work items |
| `translator.py` | sw/fr translation as verified claim revisions, retry then omit |
| `review.py` | Human review: list unreviewed renderings, append-only reviewed revisions plus reviewer ledger, `python -m agents.review` |
| `recap.py` | Recap Editor: section selection from key moments, text assembled by joining renderings, recap-level claims through the Verifier |
| `state.py` | Match-state materialized view, re-derived and re-checked |
| `recovery.py` | Retry with backoff, circuit breaker, work items with leases |
| `pipeline.py` | Match pipeline: rules, explain/verify, translation branch, state, recap, timings |
| `scripted.py` | Deterministic offline completion provider used to record cassettes |
| `acceptance.py` | `make accept-agents` harness: replay on the demo match, full validation, fault injection |

## Requirement coverage

| Requirement | Code | Tests |
|---|---|---|
| 1.1 rules claims from templates, no model | `rules.py`, `templates.py` | `test_rules.py::test_goal_high_xg_and_period_summary_are_valid_fixture_claims`, `test_high_xg_shot_triggers...`, `test_lead_change_trigger...`, `test_rules_claims_are_deterministic_and_never_call_a_model` |
| 1.2 insight tools + `propose_claim` schema feedback | `analyst.py` | `test_llm_agents.py::test_insight_analyst_agent_loop_drives_tools_and_feeds_errors_back`, `test_invalid_proposal_returns_schema_errors_and_does_not_allocate` |
| 1.3 code sets identity fields, salience bounds | `rules.py`, `analyst.py` | `test_rules.py::test_goal_high_xg...`, `test_llm_agents.py::test_propose_claim_validates_and_system_sets_identity_fields` |
| 1.4 causal only for registered patterns | `analyst.py` | `test_llm_agents.py::test_causal_proposal_requires_registered_pattern_dependency`, `test_causal_proposal_succeeds...` |
| 2.1 narrator only wording | `narrator.py` | `test_llm_agents.py::test_narrator_rewrite_replays_exact_cassette_without_mutating_semantics` |
| 2.2 code forms claim with `supersedes`, sends to Verifier | `workflow.py` | `test_workflow.py::test_rejection_hands_failure_codes_and_hint_to_narrator_and_reverifies` |
| 2.3 failure codes, checks, hint, max 3 attempts | `narrator.py`, `workflow.py` | `test_workflow.py::test_third_rejection...`, `test_llm_agents.py::test_narrator_rejection_then_fix_through_the_workflow_replays_offline` |
| 2.4 abandon and template fallback | `workflow.py` | `test_workflow.py::test_third_rejection_falls_back...`, `test_third_rejection_with_failed_fallback_abandons_the_lineage` |
| 3.1 translated renderings, reviewed false | `translator.py` | `test_translator.py::test_translation_is_appended_as_claim_revision_and_verified` |
| 3.2 verifier per translation, retry 2, omit | `translator.py` | `test_translator.py::test_failed_translation_is_retried_then_accepted`, `test_translation_is_omitted_after_three_rejections` |
| 3.3 glossary loaded and passed | `translator.py`, `config/glossary.*.json` | `test_translator.py::test_glossaries_exist...`, `test_glossary_is_passed_to_the_translator_model` |
| 3.4 review tool, append-only revision, reviewer | `review.py` | `test_review.py` (6 tests incl. CLI) |
| 4.1 explicit handoffs and conditional edges | `workflow.py::LINEAGE_GRAPH` | `test_workflow.py::test_declared_graph_has_the_required_handoffs_and_conditional_edges` |
| 4.2 only Store and bus | `workflow.py` | `test_workflow.py::test_agents_coordinate_only_through_the_store_and_bus` |
| 4.3 concurrent claims, ordered lineage | `workflow.py::process_claims` | `test_workflow.py::test_process_claims_runs_lineages_concurrently_and_keeps_each_lineage_ordered` |
| 5.1 retry backoff then release with failure | `recovery.py`, `workflow.py` | `test_recovery.py::test_narrator_failure_is_retried_then_released_not_dropped` |
| 5.2 breaker open: fast path only, pending | `recovery.py`, `workflow.py` | `test_recovery.py::test_open_breaker_skips_the_narrator_and_marks_llm_work_pending`, `test_open_breaker_still_runs_the_deterministic_fast_path` |
| 5.3 restart without duplicates | `workflow.py`, `ids.py` | `test_recovery.py::test_expired_lease_is_recovered_on_restart`, `test_workflow.py::test_workflow_seeds_the_allocator_so_lineage_ids_never_collide` |
| 6.1 fast path p95 < 1.5 s | `pipeline.py` | `test_pipeline.py::test_fast_and_narrative_paths_meet_their_latency_tiers_in_replay`, acceptance |
| 6.2 narrative path p95 < 8 s | `pipeline.py` | same |
| 6.3 spans per stage | `pipeline.py`, `workflow.py` | spans `interpret`, `explain`, `verify` emitted on every run |
| 7.1 recap selection, joined text | `recap.py`, `state.py` | `test_recap.py::test_recap_editor_joins_verified_renderings...`, `test_match_state_builder_reproduces_the_contract_fixture` |
| 7.2 recap-level claim through Verifier | `recap.py` | `test_recap.py::test_recap_level_claim_must_pass_the_verifier_before_it_is_stored`, acceptance |
| 8.1 replay determinism | `scripted.py`, `acceptance.py` | `test_pipeline.py::test_pipeline_runs_end_to_end..._replays_identically`, acceptance replay twice |

## Measured targets (replay, this machine)

From `make accept-agents` (also printed by the harness):

- fast path: p95 17.92 ms, median 16.35 ms (target < 1500 ms)
- narrative path: p95 26.8 ms (target < 8000 ms)
- recap: 6.87 ms
- happy path: 5 stored claims, 7 verdicts, 2 translations, 1 recap section
- fault injection: judge-down leaves 2 pending items including the recap stage;
  model timeout releases the work item with the error recorded; crash restart
  finishes at attempt 2 with no duplicates.

These are replay numbers (no model latency), so they verify the pipeline overhead and
the harness, not live model latency. Live numbers must be recorded separately.

## Known gaps

- **Requirement 4.1 is PARTIAL and needs human sign-off:** it says the pipeline
  "SHALL be a Microsoft Agent Framework workflow", and this build runs a hand-written
  engine instead. `agent-framework` is not installed in the offline worktree venv and
  cannot be installed without network access. The handoff graph
  (`LINEAGE_GRAPH`), the conditional rejection edge and the verified branches are
  declared and tested, and agent logic sits behind an `Agent` protocol so that
  swapping the engine is confined to `workflow.py`. This deviation is recorded in
  `.agent/QUESTIONS.md` and must be accepted or re-scheduled by a human with MAF
  available; it cannot be completed offline.
- **Spec 03 Verifier is not merged.** `ContractVerifier` implements the deterministic
  layer of its design (evidence, as-of, assertion support, numeric recomputation,
  causal fail-closed, numeric/name rendering pre-pass, translation numbers/names).
  Judge-based entailment is out of scope offline; a claim needing the judge is never
  marked verified by this stand-in. Wire the real Verifier through the same protocol.
- **Spec 05 overlay compiler is not merged.** Verified claims are published on the
  bus; the graph declares the branch.
- **Review revisions cannot be stored in `MemoryStore`** (it only accepts appended
  renderings). The review tool keeps its own append-only claims log and reviewer
  ledger; a cross-lane request is in `.agent/QUESTIONS.md`.
- **Causal proposals** use a simplified registered pattern (forced turnover to
  possession change) rather than the full spec 03 registry.
- Concurrent processing (`max_workers > 1`) keeps lineage ordering and unique ids but
  not byte-identical Store ordering; sequential replay is byte-deterministic. The
  pipeline routes through `AgentWorkflow.process_claims` when `max_workers > 1`.
- The work-item table (`recovery.WorkQueue`) is in-process. The crash-restart test
  reuses the same store and queue objects across the simulated restart; the
  no-duplicate property is protected by idempotent writes and id seeding, but durable
  work items belong in the Store implementation owned by the infrastructure lane.
- Per-task review files (`.agent/REVIEW-t<N>-r<K>.md`) do not exist: subagent nesting
  is blocked in this environment (depth limit 1), so the per-task review loop could not
  run. The lane review is the only independent review; a human decides whether that is
  sufficient.
- Swahili/French template and glossary text is synthetic and marked `human_reviewed`
  by the template table; product requirement 4 (native-quality Swahili, human reviewed)
  still needs a real reviewer before the demo.

## Review

Lane review round 1 returned CHANGES_REQUESTED (2 blockers, 6 majors, 7 minors); all
blockers and majors were fixed in `b0857ae`, and the re-review appended **APPROVE**
(the review-test selector change in `1971aa4` was approved). Residual non-blocking
minors were then closed: a permanent concurrent pipeline test (F9a), the `recap_claim`
span assertion plus a cross-lane telemetry request in `.agent/QUESTIONS.md` (F6a), and
dedicated Translator/Recap Editor verdict-ownership tests (F13a). F8 (Microsoft Agent
Framework, requirement 4.1) remains documented for human sign-off and is not faked.
