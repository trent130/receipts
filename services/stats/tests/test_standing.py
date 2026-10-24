"""Task 3: standing snapshots (requirements 1.1 and 2.1)."""

from __future__ import annotations

import copy

import pytest
import stats_ref
import validate as contracts
from stats.service import StatsRequestError, StatsService
from stats.standing import (
    REFRESH_INTERVAL_MS,
    ROLLING_WINDOW_MS,
    STANDING_TEAM_METRICS,
    StandingScheduler,
)
from support import MATCH_ID

TEAM_IDS = ("t_ngt", "t_ald")


def frames_at(fixture_events, times) -> list[dict]:
    """A valid stream of kick-off plus one tracking frame at each match time."""
    events = [copy.deepcopy(event) for event in fixture_events[:3]]
    template = copy.deepcopy(fixture_events[9])
    for index, match_time_ms in enumerate(times, start=1):
        seq = len(events) + 1
        frame = copy.deepcopy(template)
        frame["seq"] = seq
        frame["event_id"] = f"ev_{seq:07d}"
        frame["match_time_ms"] = match_time_ms
        frame["payload"]["frame_index"] = index
        events.append(frame)
    return events


def frame_only_stream(fixture_events, end_ms: int = 65_000) -> list[dict]:
    """A valid stream of kick-off plus one tracking frame per second."""
    return frames_at(fixture_events, range(1000, end_ms + 1, 1000))


def drive(events, *, start: int = 3, **scheduler_kwargs):
    service = StatsService(events[:start])
    scheduler = StandingScheduler(service, **scheduler_kwargs)
    triggers: list[tuple[int, int]] = []
    documents: list[dict] = []
    for event in events[start:]:
        service.add_event(event)
        emitted = scheduler.on_event(event)
        if emitted:
            triggers.append((event["seq"], event["match_time_ms"]))
            documents.extend(emitted)
    return service, scheduler, triggers, documents


def test_every_non_frame_event_refreshes_both_windows_for_both_teams(fixture_events):
    service, scheduler, triggers, documents = drive(fixture_events)
    assert [match_time for _, match_time in triggers] == [
        1200,
        3400,
        5000,
        6100,
        6100,
        8000,
        12000,
        12100,
        18000,
        20500,
        2_820_000,
    ]
    expected: list[tuple[int, dict[str, int]]] = []
    for seq, match_time in triggers:
        windows = [{"from_ms": 0, "to_ms": match_time}]
        if match_time > ROLLING_WINDOW_MS:
            windows.insert(
                0,
                {"from_ms": match_time - ROLLING_WINDOW_MS, "to_ms": match_time},
            )
        expected.extend((seq, window) for window in windows)
    # Early in the match the rolling and whole-match windows coincide, so the scheduler
    # emits one document rather than publishing the same id twice.
    assert [(doc["as_of_seq"], doc["window"]) for doc in documents] == expected
    assert [int(doc["snapshot_id"][5:]) for doc in documents] == list(
        range(1, len(documents) + 1)
    )
    assert contracts.check_snapshots(documents, service.events) == []

    for document, (seq, _) in zip(documents, expected, strict=True):
        context = stats_ref.StatsContext(fixture_events, seq)
        assert document["match_id"] == MATCH_ID
        assert contracts.validate_snapshot(document) == []
        assert [entity["subject"]["entity_id"] for entity in document["entities"]] == list(
            TEAM_IDS
        )
        for entity in document["entities"]:
            expected_metrics = {
                metric: context.metric(entity["subject"], metric, document["window"])
                for metric in STANDING_TEAM_METRICS
            }
            expected_metrics = {
                key: value for key, value in expected_metrics.items() if value is not None
            }
            assert entity["metrics"] == expected_metrics
            assert set(entity["metrics"]) == set(STANDING_TEAM_METRICS)
    assert scheduler.last_refresh_seq == triggers[-1][0]
    assert scheduler.last_refresh_ms == triggers[-1][1]


def test_rolling_window_slides_while_the_whole_match_window_grows(fixture_events):
    _, _, triggers, documents = drive(fixture_events)
    rolling, whole = documents[-2], documents[-1]
    assert triggers[-1] == (16, 2_820_000)
    assert rolling["window"] == {"from_ms": 2_520_000, "to_ms": 2_820_000}
    assert whole["window"] == {"from_ms": 0, "to_ms": 2_820_000}
    # The rolling window no longer contains the 20.5 s shot; the whole match does.
    rolling_shots = {
        entity["subject"]["entity_id"]: entity["metrics"]["shots"]
        for entity in rolling["entities"]
    }
    whole_shots = {
        entity["subject"]["entity_id"]: entity["metrics"]["shots"]
        for entity in whole["entities"]
    }
    assert rolling_shots == {"t_ngt": 0.0, "t_ald": 0.0}
    assert whole_shots == {"t_ngt": 1.0, "t_ald": 0.0}


def test_at_exactly_the_rolling_window_boundary_only_one_document_is_emitted(fixture_events):
    _, _, triggers, documents = drive(frames_at(fixture_events, [1000, 300_000]))
    assert [match_time for _, match_time in triggers] == [1000, 300_000]
    assert len(documents) == 2
    assert documents[1]["window"] == {"from_ms": 0, "to_ms": 300_000}

    # One millisecond later the rolling window is distinct from the whole match.
    _, _, _, documents = drive(frames_at(fixture_events, [300_001]))
    assert [document["window"] for document in documents] == [
        {"from_ms": 1, "to_ms": 300_001},
        {"from_ms": 0, "to_ms": 300_001},
    ]


def test_frames_refresh_at_least_every_30_seconds_of_match_time(fixture_events):
    events = frame_only_stream(fixture_events)
    service, _, triggers, documents = drive(events)
    times = [match_time for _, match_time in triggers]
    assert times == [1000, 31_000, 61_000]
    assert all(
        later - earlier <= REFRESH_INTERVAL_MS
        for earlier, later in zip(times, times[1:], strict=False)
    )
    assert len(documents) == len(triggers)
    assert contracts.check_snapshots(documents, service.events) == []


def test_no_snapshot_is_built_for_the_zero_time_kick_off_events(fixture_events):
    service = StatsService(fixture_events[:1])
    scheduler = StandingScheduler(service)
    assert scheduler.on_event(fixture_events[0]) == []
    service.add_event(fixture_events[1])
    assert scheduler.on_event(fixture_events[1]) == []
    service.add_event(fixture_events[2])
    assert scheduler.on_event(fixture_events[2]) == []
    assert scheduler.last_refresh_seq is None
    assert scheduler.last_refresh_ms is None


def test_replaying_an_event_does_not_duplicate_documents(fixture_events):
    service = StatsService(fixture_events[:3])
    scheduler = StandingScheduler(service)
    event = fixture_events[3]
    service.add_event(event)
    first = scheduler.on_event(event)
    assert len(first) == 1
    assert scheduler.on_event(event) == []
    assert scheduler.on_event(event) == []
    assert scheduler.last_refresh_seq == event["seq"]


def test_a_failed_refresh_is_retried_without_advancing_state(fixture_events, monkeypatch):
    service = StatsService(fixture_events[:3])
    scheduler = StandingScheduler(service)
    event = fixture_events[3]
    service.add_event(event)
    original = service.snapshot
    calls = 0

    def flaky(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise StatsRequestError("transient failure")
        return original(*args, **kwargs)

    monkeypatch.setattr(service, "snapshot", flaky)
    with pytest.raises(StatsRequestError, match="transient"):
        scheduler.on_event(event)
    assert scheduler.last_refresh_seq is None
    assert scheduler.last_refresh_ms is None

    documents = scheduler.on_event(event)
    assert len(documents) == 1
    assert scheduler.last_refresh_seq == event["seq"]
    assert scheduler.last_refresh_ms == event["match_time_ms"]


def test_scheduler_rejects_bad_event_envelopes(fixture_events):
    scheduler = StandingScheduler(StatsService(fixture_events))
    for event in (
        {"seq": 0, "match_time_ms": 1, "type": "pass"},
        {"seq": 1, "match_time_ms": -1, "type": "pass"},
        {"seq": 1, "match_time_ms": "1", "type": "pass"},
    ):
        with pytest.raises(ValueError):
            scheduler.on_event(event)


@pytest.mark.parametrize("name", ["rolling_window_ms", "refresh_interval_ms"])
@pytest.mark.parametrize("value", [0, -1, 1.5, True])
def test_window_configuration_must_be_positive_integers(fixture_events, name, value):
    with pytest.raises(ValueError, match=name):
        StandingScheduler(StatsService(fixture_events), **{name: value})
