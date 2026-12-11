# Lane report: stats engine (spec 02)

Branch `lane/02-stats-engine`, worktree `receipts-wt/stats`. Owned paths:
`services/stats/` and `make/lane-stats.mk`.

## What was built

A thin deterministic service over the frozen `contracts/stats_ref.py`; no formula is
reimplemented in the lane.

| Module | Responsibility |
|---|---|
| `stats/service.py` | `StatsService.snapshot()`, `recompute()`, `match_state()`, `restore_snapshots()`. Request normalisation, 4 dp contract validation, `StatsContext` LRU per `as_of_seq`, per-match `snap_` ids. |
| `stats/cache.py` | Request-keyed snapshot dedupe (canonical entity/metric order) with emitted-key aliases, so an identical request keeps one id across restarts. |
| `stats/standing.py` | `StandingScheduler` (5-minute and whole-match team snapshots on every non-frame event and every 30 s), `ThresholdConfig`/`ThresholdDetector` (speed and distance defaults, match-time cooldown). |
| `stats/state.py` | `build_match_state()` (status, score, whole-match snapshot, key moments from the Store's eligible claims; schema and `check_match_state` revalidated) and `MatchStateBuilder` for boundary events. |
| `stats/runner.py` | `StatsRunner` subscribing to `events`, publishing `snapshots`, threshold notices and `matchstate`; restart recovery (ids, cooldowns, standing, states, bus reconciliation); `run_local()`. |
| `stats/stream.py`, `stats/version.py` | Validating stream loading and the stats-engine version refusal. |
| `stats/__main__.py` | `python -m stats --events ... --snapshots-out ... --state-out ...` used by the acceptance target. |

## Requirement coverage

| Requirement | Where |
|---|---|
| 1.1 snapshot eligibility on non-frame events | `standing.py`, `runner.py`; `test_standing.py`, `test_runner.py` |
| 1.2 validated snapshots from `stats_ref` | `service.py`; `test_service.py`, `test_windows.py`, `test_differential.py` |
| 1.3 omit undefined, reject out-of-scope metrics | `service.py`; `test_service.py`, differential test |
| 1.4 monotonic ids and same id for the same request | `cache.py`, `service.py`; `test_dedupe.py` |
| 1.5 record and enforce `stats_engine_version` | `version.py`, `service.py`; `test_service.py`, `test_smoke.py` |
| 2.1 rolling and whole-match standing snapshots | `standing.py`; `test_standing.py`, `test_runner.py` |
| 2.2/2.3 threshold config, cooldown, minimal snapshot, notice | `standing.py`, `runner.py`; `test_thresholds.py`, `test_runner.py` |
| 3.1/3.2 match state content and boundary/on-demand refresh | `state.py`; `test_state.py`, `test_runner.py` |
| 4.1 `recompute` without stale caching | `service.py`; `test_service.py` |
| 5.1 p95 under 100 ms | `test_benchmark.py` - measured **p95 9.39 ms** (p50 4.21 ms, max 10.37 ms) on the 90-minute demo seed (8001 events), 100 distinct snapshot requests |
| 5.2 incremental accumulators only if needed | not needed; the wrapper met 5.1 with >10x headroom |
| 6.1 differential test versus `stats_ref` | `test_differential.py` - 1000 seeded random subject/metric/window/as-of requests, exact equality |
| 6.2 `validate.py --snapshots` on demo output | `test_differential.py` and `make accept-stats` - `OK: 1701 events, 2 snapshots, state` |

## Acceptance

```
make accept-stats
# 291 passed
# python -m stats --events tests/golden/demo-20min.jsonl --snapshots-out ... --state-out ...
# contracts/validate.py tests/golden/demo-20min.jsonl --snapshots ... --state ...
# OK: 1701 events, 2 snapshots, state
```

`make contracts` is 265 passed; `ruff check services/stats` is clean.

## Known gaps and open items

- **Tasks 3 (standing), 4 (thresholds) and 6 (runner) are not ticked.** Tasks 3 and 4
  reached the three-round review cap; their fixes are green (`ab9133b`, `c129ce5`) but
  need a human/fourth review. Task 6's round-2 findings are fixed
  (`1284e90`, `f58ef47`) and it awaits a round-3 review. See `.agent/QUESTIONS.md`.
- **Threshold notices have no contract schema or bus topic.** The frozen topic list has
  no `notices` topic, so the runner publishes the internal notice on `snapshots`
  immediately after the snapshot it cites; the overlay compiler consumes it by
  convention. A shared topic/schema is a contract revision (`.agent/QUESTIONS.md`).
- **A threshold snapshot does not record the threshold that fired** (frozen snapshot
  schema), so a restart with a changed threshold can only fail closed rather than
  relabel the fire (`.agent/QUESTIONS.md`).
- **The frozen validators are lenient where the lane is strict**: they accept
  NaN/Infinity and duplicate/one-sided team ids. The engine rejects both at ingestion
  and refuses to emit non-finite numbers (`.agent/QUESTIONS.md`).
- **Independent review pending.** The session could not spawn a reviewer (subagent
  depth limit), so `.agent/REVIEW-t7-9-r1.md` is a self-review with verdict
  `PENDING-INDEPENDENT-REVIEW`, not an approval.
