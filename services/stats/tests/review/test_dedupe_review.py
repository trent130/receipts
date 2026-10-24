"""Review tests for task 2, requirement 1.4.

These pin three behaviours the lane suite does not currently distinguish:

* ``from_ms`` is half of the snapshot window, so it must be part of the dedupe key.
  The lane key test only varies ``to_ms``; a key that drops ``from_ms`` still passes
  the whole lane suite and returns the wrong document for ``[6100, 20500]`` after
  ``[0, 20500]``.
* A cache *hit* must also be a copy. The lane mutation test mutates the first
  (uncached) return, which is safe even when ``get_or_create`` returns the stored
  object on a hit; it never checks that mutating a hit leaves the cache pristine.
* The cache lock must be held while ``build`` runs. The lane concurrency test uses a
  barrier but no forced interleaving, so a lock-free ``get_or_create`` passes it; a
  build that blocks deterministically exposes the duplicate build.
"""

from __future__ import annotations

import copy
import threading

import pytest
import stats_ref
import validate as contracts
from stats.cache import SnapshotCache
from stats.service import StatsRequestError, StatsService
from support import MATCH_ID, player, team

WINDOW = {"from_ms": 0, "to_ms": 20500}
TEAM_REQ = [{"subject": team("t_ngt"), "metrics": ["goals", "shots", "passes"]}]


def test_from_ms_is_part_of_the_dedupe_key(fixture_events):
    service = StatsService(fixture_events)
    whole = service.snapshot(MATCH_ID, 15, dict(WINDOW), copy.deepcopy(TEAM_REQ))
    clipped = service.snapshot(
        MATCH_ID, 15, {"from_ms": 6100, "to_ms": 20500}, copy.deepcopy(TEAM_REQ)
    )

    assert clipped["snapshot_id"] != whole["snapshot_id"]
    assert clipped["window"] == {"from_ms": 6100, "to_ms": 20500}
    assert clipped != whole

    ctx = stats_ref.StatsContext(fixture_events, 15)
    window = {"from_ms": 6100, "to_ms": 20500}
    for metric, value in clipped["entities"][0]["metrics"].items():
        assert value == ctx.metric(team("t_ngt"), metric, window)
    # The pass at 3400 ms is inside the whole window but outside the clipped one.
    assert clipped["entities"][0]["metrics"]["passes"] == 1.0
    assert whole["entities"][0]["metrics"]["passes"] == 3.0
    assert contracts.check_snapshots([whole, clipped], fixture_events) == []


def test_mutating_a_cache_hit_does_not_corrupt_the_cached_document(fixture_events):
    service = StatsService(fixture_events)
    first = service.snapshot(MATCH_ID, 15, dict(WINDOW), copy.deepcopy(TEAM_REQ))
    pristine = copy.deepcopy(first)

    # The second call is a cache hit; mutate everything a caller can reach.
    hit = service.snapshot(MATCH_ID, 15, dict(WINDOW), copy.deepcopy(TEAM_REQ))
    assert hit["snapshot_id"] == first["snapshot_id"]
    hit["snapshot_id"] = "snap_9999999"
    hit["entities"][0]["metrics"]["passes"] = 99.0
    hit["entities"].append({"subject": team("t_ald"), "metrics": {"goals": 99.0}})
    hit["window"]["to_ms"] = 1

    third = service.snapshot(MATCH_ID, 15, dict(WINDOW), copy.deepcopy(TEAM_REQ))
    assert third == pristine
    assert third["entities"][0]["metrics"]["passes"] == 3.0
    assert contracts.validate_snapshot(third) == []
    assert contracts.check_snapshots([third], fixture_events) == []


class _SignallingKey:
    """A hashable key that tells the test when a second caller looks it up."""

    def __init__(self) -> None:
        self.hashes = 0
        self.second_lookup = threading.Event()
        self._lock = threading.Lock()

    def __hash__(self) -> int:
        with self._lock:
            self.hashes += 1
            if self.hashes >= 2:
                self.second_lookup.set()
        return 42

    def __eq__(self, other: object) -> bool:
        return self is other


def test_cache_builds_once_for_concurrent_identical_keys():
    cache = SnapshotCache()
    key = _SignallingKey()
    started = threading.Event()
    release = threading.Event()
    calls = 0
    calls_lock = threading.Lock()
    results: list[dict] = []
    errors: list[BaseException] = []

    def build() -> dict:
        nonlocal calls
        with calls_lock:
            calls += 1
        started.set()
        if not release.wait(5):
            raise AssertionError("build was not released")
        return {"snapshot_id": "snap_0000001", "entities": []}

    def worker(ready: threading.Event) -> None:
        try:
            ready.set()
            results.append(cache.get_or_create(key, build))
        except BaseException as exc:  # surfaced below
            errors.append(exc)

    first = threading.Thread(target=worker, args=(threading.Event(),))
    first.start()
    assert started.wait(5), "the first build never started"

    second_ready = threading.Event()
    second = threading.Thread(target=worker, args=(second_ready,))
    second.start()
    assert second_ready.wait(5), "the second caller never started"
    # A lock-free cache hashes the key in the second caller while the first build
    # is blocked. A locked cache cannot: the second caller is waiting on the lock.
    entered = key.second_lookup.wait(0.5)
    release.set()
    first.join(5)
    second.join(5)

    assert not entered, "the second caller entered the cache while build was running"
    assert errors == []
    assert not first.is_alive() and not second.is_alive()
    assert calls == 1, f"build ran {calls} times for one key"
    assert len(results) == 2
    assert results[0] == results[1]
    # Each caller must receive its own copy, including the waiting caller.
    results[0]["snapshot_id"] = "snap_9999999"
    assert results[1]["snapshot_id"] == "snap_0000001"


def test_rejected_build_after_a_success_does_not_consume_an_id(fixture_events):
    service = StatsService(fixture_events)
    first = service.snapshot(MATCH_ID, 15, dict(WINDOW), copy.deepcopy(TEAM_REQ))
    assert first["snapshot_id"] == "snap_0000001"

    with pytest.raises(StatsRequestError, match="defined"):
        service.snapshot(
            MATCH_ID,
            8,
            {"from_ms": 0, "to_ms": 6100},
            [{"subject": player("p_101"), "metrics": ["pass_accuracy_pct"]}],
        )

    after = service.snapshot(
        MATCH_ID,
        15,
        {"from_ms": 0, "to_ms": 20500},
        [{"subject": team("t_ald"), "metrics": ["goals"]}],
    )
    assert after["snapshot_id"] == "snap_0000002"
