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
    StandingError,
    StandingScheduler,
)
from support import MATCH_ID

TEAM_IDS = ("t_ngt", "t_ald")
REQUIRED_STANDING_METRICS = {
    "control_index",
    "pressure_index",
    "rhythm_index",
    "possession_pct",
    "xg",
    "shots",
}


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


def all_non_frame_types_stream(fixture_events) -> list[dict]:
    """Fixture through the 20.5 s shot plus card, foul, substitution and boundaries."""
    events = [copy.deepcopy(event) for event in fixture_events[:15]]

    card = copy.deepcopy(fixture_events[3])
    card.update(seq=16, event_id="ev_0000016", match_time_ms=20_600, type="card")
    card["payload"] = {"card": "yellow", "reason": "foul"}
    events.append(card)

    foul = copy.deepcopy(fixture_events[3])
    foul.update(seq=17, event_id="ev_0000017", match_time_ms=20_700, type="foul")
    foul["payload"] = {"fouled_player_id": "p_205"}
    events.append(foul)

    substitution = copy.deepcopy(fixture_events[3])
    substitution.update(
        seq=18, event_id="ev_0000018", match_time_ms=20_800, type="substitution"
    )
    substitution["payload"] = {"player_off_id": "p_108", "player_on_id": "p_109"}
    for key in ("player_id", "location", "possession_id"):
        substitution.pop(key, None)
    events.append(substitution)

    half_time_end = copy.deepcopy(fixture_events[15])
    half_time_end.update(seq=19, event_id="ev_0000019")
    events.append(half_time_end)

    second_half_start = copy.deepcopy(fixture_events[1])
    second_half_start.update(
        seq=20, event_id="ev_0000020", match_time_ms=2_820_000, period=2
    )
    second_half_start["payload"] = {"home_attacking_towards": "-x"}
    events.append(second_half_start)

    second_half_pass = copy.deepcopy(fixture_events[3])
    second_half_pass.update(
        seq=21, event_id="ev_0000021", match_time_ms=2_821_000, period=2
    )
    events.append(second_half_pass)

    full_time = copy.deepcopy(fixture_events[15])
    full_time.update(
        seq=22, event_id="ev_0000022", match_time_ms=2_822_000, period=2
    )
    full_time["payload"] = {"added_time_ms": 0, "is_final": True}
    events.append(full_time)
    return events


def drive(events, *, start: int = 3, **scheduler_kwargs):
    service = StatsService(events[:start])
    scheduler = StandingScheduler(service, start_after_seq=start, **scheduler_kwargs)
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


def test_a_failed_refresh_is_recovered_when_a_later_event_arrives(
    fixture_events, monkeypatch
):
    service = StatsService(fixture_events[:3])
    scheduler = StandingScheduler(service)
    service.add_event(fixture_events[3])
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
        scheduler.on_event(fixture_events[3])
    # The catch-up batch (seq 1-4) is rolled back as a unit.
    assert scheduler.next_seq == 1

    # The later event triggers a catch-up: seq 4 is retried, then seq 5 is processed.
    service.add_event(fixture_events[4])
    documents = scheduler.on_event(fixture_events[4])
    assert [document["as_of_seq"] for document in documents] == [4, 5]
    assert scheduler.next_seq == 6


def test_a_failure_inside_a_catch_up_batch_does_not_lose_earlier_documents(
    fixture_events, monkeypatch
):
    service = StatsService(fixture_events[:6])
    scheduler = StandingScheduler(service, start_after_seq=3)
    original = service.snapshot
    calls = 0

    def flaky(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise StatsRequestError("transient failure")
        return original(*args, **kwargs)

    monkeypatch.setattr(service, "snapshot", flaky)
    with pytest.raises(StatsRequestError, match="transient"):
        scheduler.on_event(fixture_events[5])  # seq 6: seq 4 builds, seq 5 fails
    assert scheduler.next_seq == 4

    documents = scheduler.on_event(fixture_events[5])
    assert [document["as_of_seq"] for document in documents] == [4, 5, 6]
    assert scheduler.next_seq == 7


def test_a_failed_forced_frame_is_retried_with_force(fixture_events, monkeypatch):
    service = StatsService(fixture_events[:10])
    scheduler = StandingScheduler(service, start_after_seq=8)
    original = service.snapshot
    calls = 0

    def flaky(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise StatsRequestError("transient failure")
        return original(*args, **kwargs)

    monkeypatch.setattr(service, "snapshot", flaky)
    with pytest.raises(StatsRequestError, match="transient"):
        scheduler.on_event(fixture_events[9])  # seq 10, the forced resume frame
    assert scheduler.next_seq == 9

    documents = scheduler.on_event(fixture_events[9])
    assert [document["as_of_seq"] for document in documents] == [9, 10]
    assert scheduler.next_seq == 11


def test_an_out_of_order_delivery_catches_up_in_sequence(fixture_events):
    service = StatsService(fixture_events[:6])
    scheduler = StandingScheduler(service, start_after_seq=3)
    first = scheduler.on_event(fixture_events[3])  # seq 4
    assert [document["as_of_seq"] for document in first] == [4]
    skipped = scheduler.on_event(fixture_events[5])  # seq 6, seq 5 never delivered
    assert [document["as_of_seq"] for document in skipped] == [5, 6]
    assert scheduler.next_seq == 7
    late = scheduler.on_event(fixture_events[4])  # seq 5, now a true replay
    assert late == []
    assert scheduler.next_seq == 7


def test_default_cursor_replays_a_preloaded_service_instead_of_skipping(fixture_events):
    service = StatsService(fixture_events[:6])
    scheduler = StandingScheduler(service)
    assert scheduler.next_seq == 1
    documents = scheduler.on_event(fixture_events[3])  # seq 4
    assert [document["as_of_seq"] for document in documents] == [4]
    assert scheduler.next_seq == 5

    resumed = StandingScheduler(StatsService(fixture_events[:6]), start_after_seq=3)
    assert resumed.next_seq == 4


def test_event_not_in_the_service_stream_is_refused(fixture_events):
    scheduler = StandingScheduler(StatsService(fixture_events[:3]))
    with pytest.raises(StandingError, match="not in the service stream"):
        scheduler.on_event(fixture_events[3])  # seq 4 was never ingested


def test_standing_snapshot_carries_exactly_the_required_metrics(fixture_events):
    service = StatsService(fixture_events[:3])
    scheduler = StandingScheduler(service)
    event = fixture_events[3]
    service.add_event(event)
    documents = scheduler.on_event(event)
    assert len(documents) == 1
    assert set(STANDING_TEAM_METRICS) == REQUIRED_STANDING_METRICS
    context = stats_ref.StatsContext(fixture_events, event["seq"])
    for entity in documents[0]["entities"]:
        # The literal requirement set, not the implementation's constant.
        assert set(entity["metrics"]) == REQUIRED_STANDING_METRICS
        for metric in REQUIRED_STANDING_METRICS:
            value = context.metric(entity["subject"], metric, documents[0]["window"])
            assert value is not None
            assert entity["metrics"][metric] == value


def test_every_non_frame_event_type_triggers_a_snapshot(fixture_events):
    events = all_non_frame_types_stream(fixture_events)
    assert contracts.check_event_stream(events) == []
    service, _, triggers, documents = drive(events)
    expected = [
        (event["seq"], event["match_time_ms"])
        for event in events
        if event["type"] != "tracking_frame" and event["match_time_ms"] > 0
    ]
    assert triggers == expected
    assert (19, 2_820_000) in triggers  # period_end
    assert (20, 2_820_000) in triggers  # period_start at the same match time
    assert (22, 2_822_000) in triggers  # final period_end
    assert len({document["snapshot_id"] for document in documents}) == len(documents)
    assert contracts.check_snapshots(documents, service.events) == []
    assert all(contracts.validate_snapshot(document) == [] for document in documents)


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
