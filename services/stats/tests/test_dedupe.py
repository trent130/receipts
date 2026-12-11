"""Task 2: monotonic snapshot ids and request-keyed dedupe (requirement 1.4).

An identical request means the same match, ``as_of_seq``, window, subjects and metric
sets. The first request allocates ``snap_0000001``; repeats return the same document
without consuming another id.
"""

from __future__ import annotations

import copy
import re
import threading

import pytest
import stats_ref
import validate as contracts
from stats.service import StatsRequestError, StatsService
from support import MATCH_ID, player, team

WINDOW = {"from_ms": 0, "to_ms": 20500}
NGT_GOALS = [{"subject": team("t_ngt"), "metrics": ["goals"]}]
ID_PATTERN = re.compile(r"snap_\d{7}")


def _snapshot(service, requests=None, *, as_of=15, window=None):
    return service.snapshot(
        MATCH_ID,
        as_of,
        dict(window or WINDOW),
        copy.deepcopy(requests or NGT_GOALS),
    )


def test_identical_requests_return_the_same_id_and_document(fixture_events):
    service = StatsService(fixture_events)
    first = _snapshot(service)
    second = _snapshot(service)
    assert first["snapshot_id"] == second["snapshot_id"] == "snap_0000001"
    assert first == second
    assert ID_PATTERN.fullmatch(first["snapshot_id"])
    assert contracts.validate_snapshot(second) == []


def test_ids_are_monotonic_and_only_new_requests_allocate(fixture_events):
    service = StatsService(fixture_events)
    goals = _snapshot(service)
    shots = _snapshot(service, [{"subject": team("t_ngt"), "metrics": ["shots"]}])
    goals_again = _snapshot(service)
    passes = _snapshot(service, [{"subject": team("t_ngt"), "metrics": ["passes"]}])
    assert goals["snapshot_id"] == "snap_0000001"
    assert shots["snapshot_id"] == "snap_0000002"
    assert goals_again["snapshot_id"] == goals["snapshot_id"]
    assert passes["snapshot_id"] == "snap_0000003"


def test_metric_and_subject_order_do_not_allocate_new_ids(fixture_events):
    service = StatsService(fixture_events)
    first = _snapshot(
        service, [{"subject": team("t_ngt"), "metrics": ["goals", "shots"]}]
    )
    swapped_metrics = _snapshot(
        service,
        [{"subject": team("t_ngt"), "metrics": ["shots", "goals"]}],
    )
    # The first document is reused, so an id always maps to one byte sequence.
    assert swapped_metrics["snapshot_id"] == first["snapshot_id"]
    assert swapped_metrics == first

    two = _snapshot(
        service,
        [
            {"subject": team("t_ngt"), "metrics": ["goals"]},
            {"subject": team("t_ald"), "metrics": ["goals"]},
        ],
    )
    swapped_subjects = _snapshot(
        service,
        [
            {"subject": team("t_ald"), "metrics": ["goals"]},
            {"subject": team("t_ngt"), "metrics": ["goals"]},
        ],
    )
    assert swapped_subjects["snapshot_id"] == two["snapshot_id"]
    assert swapped_subjects == two


def test_each_request_component_is_part_of_the_key(fixture_events):
    service = StatsService(fixture_events)
    base = _snapshot(service)
    later_as_of = _snapshot(service, as_of=16)
    other_window = _snapshot(service, window={"from_ms": 0, "to_ms": 8000})
    other_subject = _snapshot(service, [{"subject": team("t_ald"), "metrics": ["goals"]}])
    other_metric = _snapshot(service, [{"subject": team("t_ngt"), "metrics": ["shots"]}])
    ids = [
        doc["snapshot_id"]
        for doc in (base, later_as_of, other_window, other_subject, other_metric)
    ]
    assert ids == [f"snap_{number:07d}" for number in range(1, 6)]
    assert len(set(ids)) == len(ids)
    for doc in (later_as_of, other_window, other_subject, other_metric):
        assert contracts.validate_snapshot(doc) == []


def test_rejected_requests_do_not_consume_ids(fixture_events):
    service = StatsService(fixture_events)
    with pytest.raises(StatsRequestError):
        _snapshot(service, [{"subject": team("t_ngt"), "metrics": ["goals_per_90"]}])
    with pytest.raises(StatsRequestError):
        _snapshot(service, [{"subject": team("t_ngt"), "metrics": ["max_ball_speed_kmh"]}])
    with pytest.raises(StatsRequestError, match="after the as-of"):
        _snapshot(service, as_of=8)
    with pytest.raises(StatsRequestError, match="defined"):
        _snapshot(
            service,
            [{"subject": player("p_101"), "metrics": ["pass_accuracy_pct"]}],
            as_of=8,
            window={"from_ms": 0, "to_ms": 6100},
        )
    assert _snapshot(service)["snapshot_id"] == "snap_0000001"


def test_returned_documents_are_copies_of_the_cached_document(fixture_events):
    service = StatsService(fixture_events)
    first = _snapshot(service)
    pristine = copy.deepcopy(first)
    first["snapshot_id"] = "snap_9999999"
    first["entities"][0]["metrics"]["goals"] = 99
    first["window"]["to_ms"] = 1
    second = _snapshot(service)
    assert second == pristine
    assert contracts.validate_snapshot(second) == []


def test_from_ms_is_part_of_the_key(fixture_events):
    service = StatsService(fixture_events)
    whole = _snapshot(service, [{"subject": team("t_ngt"), "metrics": ["passes"]}])
    clipped = _snapshot(
        service,
        [{"subject": team("t_ngt"), "metrics": ["passes"]}],
        window={"from_ms": 6100, "to_ms": 20500},
    )
    assert clipped["snapshot_id"] != whole["snapshot_id"]
    assert clipped["window"] == {"from_ms": 6100, "to_ms": 20500}
    # The passes at 1200 and 3400 ms are outside the clipped window.
    assert clipped["entities"][0]["metrics"]["passes"] == 1.0
    assert whole["entities"][0]["metrics"]["passes"] == 3.0


def test_mutating_a_cache_hit_does_not_corrupt_the_cache(fixture_events):
    service = StatsService(fixture_events)
    first = _snapshot(service)
    pristine = copy.deepcopy(first)
    hit = _snapshot(service)
    assert hit["snapshot_id"] == first["snapshot_id"]
    hit["snapshot_id"] = "snap_9999999"
    hit["entities"][0]["metrics"]["goals"] = 99
    hit["entities"].append({"subject": team("t_ald"), "metrics": {"goals": 99}})
    hit["window"]["to_ms"] = 1
    third = _snapshot(service)
    assert third == pristine
    assert third["entities"][0]["metrics"]["goals"] == first["entities"][0]["metrics"]["goals"]


def test_second_identical_caller_waits_for_the_in_flight_build(fixture_events, monkeypatch):
    service = StatsService(fixture_events)
    started = threading.Event()
    release = threading.Event()
    calls: list[int] = []
    original = service._build_snapshot

    def slow_build(*args, **kwargs):
        calls.append(1)
        started.set()
        if not release.wait(5):
            raise AssertionError("build was not released")
        return original(*args, **kwargs)

    monkeypatch.setattr(service, "_build_snapshot", slow_build)
    first_ids: list[str] = []
    second_ids: list[str] = []
    errors: list[BaseException] = []

    def run(into: list[str]) -> None:
        try:
            into.append(_snapshot(service)["snapshot_id"])
        except BaseException as exc:  # surfaced by the assertion below
            errors.append(exc)

    first = threading.Thread(target=run, args=(first_ids,))
    first.start()
    assert started.wait(5), "the first build never started"
    second = threading.Thread(target=run, args=(second_ids,))
    second.start()
    second.join(0.2)
    # With the cache lock held across build, the second caller cannot start a second
    # build; it waits for the first one to finish.
    assert second.is_alive(), "the second caller returned while the first build ran"
    assert calls == [1], f"build ran {len(calls)} times for one request"
    release.set()
    first.join(5)
    second.join(5)
    assert errors == []
    assert first_ids == second_ids == ["snap_0000001"]
    assert calls == [1]


def test_the_same_request_after_new_events_keeps_id_and_values(fixture_events):
    service = StatsService(fixture_events[:10])
    first = _snapshot(service, as_of=10, window={"from_ms": 0, "to_ms": 8000})
    service.extend(fixture_events[10:])
    again = _snapshot(service, as_of=10, window={"from_ms": 0, "to_ms": 8000})
    assert again == first
    assert again["snapshot_id"] == "snap_0000001"
    assert contracts.check_snapshots([again], fixture_events) == []


def test_concurrent_identical_requests_share_one_id(fixture_events):
    service = StatsService(fixture_events)
    workers = 8
    barrier = threading.Barrier(workers)
    results: list[list[str]] = []
    errors: list[BaseException] = []

    def worker() -> None:
        collected: list[str] = []
        try:
            barrier.wait()
            for _ in range(10):
                collected.append(_snapshot(service)["snapshot_id"])
        except BaseException as exc:  # surfaced by the assertion below
            errors.append(exc)
        results.append(collected)

    threads = [threading.Thread(target=worker) for _ in range(workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert [snapshot_id for batch in results for snapshot_id in batch] == [
        "snap_0000001"
    ] * (workers * 10)
    assert _snapshot(service, [{"subject": team("t_ngt"), "metrics": ["shots"]}])[
        "snapshot_id"
    ] == "snap_0000002"


def test_restore_does_not_reuse_an_id_already_allocated_in_this_process(
    fixture_events,
):
    service = StatsService(fixture_events)
    first = _snapshot(service)
    assert first["snapshot_id"] == "snap_0000001"

    service.restore_snapshots([first])
    second = _snapshot(service, [{"subject": team("t_ngt"), "metrics": ["shots"]}])
    assert second["snapshot_id"] == "snap_0000002"


def test_snapshot_values_still_match_stats_ref_after_dedupe(fixture_events):
    service = StatsService(fixture_events)
    first = _snapshot(service, [{"subject": team("t_ngt"), "metrics": ["xg", "shots"]}])
    second = _snapshot(service, [{"subject": team("t_ngt"), "metrics": ["xg", "shots"]}])
    ctx = stats_ref.StatsContext(fixture_events, 15)
    for metric, value in second["entities"][0]["metrics"].items():
        assert value == ctx.metric(team("t_ngt"), metric, WINDOW)
    assert first == second


def test_a_narrower_request_reuses_the_snapshot_that_omitted_an_undefined_metric(
    fixture_events,
):
    """The emitted-key alias: an undefined metric cannot distinguish two requests."""
    service = StatsService(fixture_events)
    as_of = 4
    window = {"from_ms": 0, "to_ms": fixture_events[as_of - 1]["match_time_ms"]}
    wide = service.snapshot(
        MATCH_ID,
        as_of,
        window,
        [{"subject": team("t_ngt"), "metrics": ["xg", "ppda"]}],
    )
    assert "ppda" not in wide["entities"][0]["metrics"]
    narrow = service.snapshot(
        MATCH_ID, as_of, window, [{"subject": team("t_ngt"), "metrics": ["xg"]}]
    )
    assert narrow["snapshot_id"] == wide["snapshot_id"]
    assert narrow == wide
