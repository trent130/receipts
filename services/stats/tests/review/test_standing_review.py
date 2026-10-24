"""Review tests for task 3, requirements 1.1 and 2.1.

The first three behaviours were round-1 findings; the lane suite now pins them too:

* the required metric set is read back from ``STANDING_TEAM_METRICS`` in the lane
  test, so a wrong constant cannot pass the suite;
* the lane test now exercises card/foul/substitution, a mid-match
  ``period_start`` and a final ``period_end``;
* the lane tests now pin failed-refresh retry and out-of-order delivery.

The resume-cursor tests pin the runner-facing contract: an explicit
``start_after_seq`` processes the unprocessed tail, replays are no-ops, and the
default must not silently treat preloaded but unprocessed events as replays.
"""

from __future__ import annotations

import copy

import pytest
import stats_ref
import validate as contracts
from stats.service import StatsRequestError, StatsService
from stats.standing import StandingScheduler

# Requirement 2.1, written out rather than imported from the implementation.
REQUIRED_STANDING_METRICS = {
    "control_index",
    "pressure_index",
    "rhythm_index",
    "possession_pct",
    "xg",
    "shots",
}


def _copy_event(fixture_events, index: int) -> dict:
    return copy.deepcopy(fixture_events[index])


def _drive(events: list[dict], *, start: int = 3):
    service = StatsService(events[:start])
    scheduler = StandingScheduler(service, start_after_seq=start)
    triggers: list[tuple[int, int, str]] = []
    documents: list[dict] = []
    for event in events[start:]:
        service.add_event(event)
        emitted = scheduler.on_event(event)
        if emitted:
            triggers.append((event["seq"], event["match_time_ms"], event["type"]))
            documents.extend(emitted)
    return service, scheduler, triggers, documents


def _all_non_frame_types_stream(fixture_events) -> list[dict]:
    """Fixture events plus every non-frame type the fixture does not exercise.

    The stream keeps the fixture's first 15 events (through the shot at 20.5 s),
    then adds a card, a foul and a substitution, a half-time ``period_end`` and
    ``period_start`` at the same match time, a second-half pass, and a final
    ``period_end``. Every appended event is schema- and semantically valid; the
    test asserts that before blaming the scheduler.
    """
    events = [copy.deepcopy(event) for event in fixture_events[:15]]

    card = _copy_event(fixture_events, 3)  # a pass, used only for its envelope
    card.update(seq=16, event_id="ev_0000016", match_time_ms=20_600, type="card")
    card["payload"] = {"card": "yellow", "reason": "foul"}
    events.append(card)

    foul = _copy_event(fixture_events, 3)
    foul.update(seq=17, event_id="ev_0000017", match_time_ms=20_700, type="foul")
    foul["payload"] = {"fouled_player_id": "p_205"}
    events.append(foul)

    substitution = _copy_event(fixture_events, 3)
    substitution.update(
        seq=18, event_id="ev_0000018", match_time_ms=20_800, type="substitution"
    )
    substitution["payload"] = {"player_off_id": "p_108", "player_on_id": "p_109"}
    for key in ("player_id", "location", "possession_id"):
        substitution.pop(key, None)
    events.append(substitution)

    half_time_end = _copy_event(fixture_events, 15)  # non-final period_end
    half_time_end.update(seq=19, event_id="ev_0000019")
    events.append(half_time_end)

    second_half_start = _copy_event(fixture_events, 1)  # period_start
    second_half_start.update(
        seq=20,
        event_id="ev_0000020",
        match_time_ms=2_820_000,
        period=2,
    )
    second_half_start["payload"] = {"home_attacking_towards": "-x"}
    events.append(second_half_start)

    second_half_pass = _copy_event(fixture_events, 3)
    second_half_pass.update(
        seq=21, event_id="ev_0000021", match_time_ms=2_821_000, period=2
    )
    events.append(second_half_pass)

    full_time = _copy_event(fixture_events, 15)
    full_time.update(
        seq=22,
        event_id="ev_0000022",
        match_time_ms=2_822_000,
        period=2,
    )
    full_time["payload"] = {"added_time_ms": 0, "is_final": True}
    events.append(full_time)
    return events


def _frames_at(fixture_events, times) -> list[dict]:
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


def test_standing_snapshot_carries_exactly_the_required_team_metrics(fixture_events):
    service = StatsService(fixture_events[:3])
    scheduler = StandingScheduler(service, start_after_seq=3)
    event = fixture_events[3]
    service.add_event(event)
    documents = scheduler.on_event(event)

    assert len(documents) == 1
    document = documents[0]
    assert contracts.validate_snapshot(document) == []
    assert contracts.check_snapshots([document], fixture_events) == []

    context = stats_ref.StatsContext(fixture_events, document["as_of_seq"])
    assert [entity["subject"]["entity_id"] for entity in document["entities"]] == [
        "t_ngt",
        "t_ald",
    ]
    for entity in document["entities"]:
        # The literal set, not the implementation's constant: a constant that drops
        # or adds a metric must fail here.
        assert set(entity["metrics"]) == REQUIRED_STANDING_METRICS
        for metric in REQUIRED_STANDING_METRICS:
            expected = context.metric(entity["subject"], metric, document["window"])
            assert expected is not None
            assert entity["metrics"][metric] == expected


def test_every_non_frame_event_type_triggers_a_snapshot(fixture_events):
    events = _all_non_frame_types_stream(fixture_events)
    # Make sure a failure below is the scheduler's, not a malformed test stream.
    assert contracts.check_event_stream(events) == []
    for event in events[15:]:
        assert contracts.validate_event(event) == []

    _, _, triggers, documents = _drive(events)
    expected = [
        (event["seq"], event["match_time_ms"], event["type"])
        for event in events
        if event["type"] != "tracking_frame" and event["match_time_ms"] > 0
    ]
    assert triggers == expected

    # Period boundaries and the extra non-frame types must produce valid documents,
    # including the half-time pair at the same match time.
    assert (19, 2_820_000, "period_end") in triggers
    assert (20, 2_820_000, "period_start") in triggers
    assert (22, 2_822_000, "period_end") in triggers
    assert contracts.check_snapshots(documents, events) == []
    assert all(contracts.validate_snapshot(document) == [] for document in documents)
    assert len({document["snapshot_id"] for document in documents}) == len(documents)


def _call(scheduler: StandingScheduler, event: dict):
    """Return ``(documents, error)``; a controlled failure is data, not a crash."""
    try:
        return scheduler.on_event(event), None
    except (ValueError, RuntimeError) as exc:
        return None, exc


def _emitted(*results) -> list[dict]:
    documents: list[dict] = []
    for result_documents, _ in results:
        if result_documents:
            documents.extend(result_documents)
    return documents


@pytest.mark.parametrize(
    ("later_index", "ingest_stop"),
    [(4, 6), (9, 10)],
    ids=["later_non_frame", "later_frame"],
)
def test_a_failed_refresh_is_not_lost_when_a_later_event_arrives(
    fixture_events, later_index, ingest_stop
):
    service = StatsService(fixture_events[:3])
    scheduler = StandingScheduler(service, start_after_seq=3)
    for event in fixture_events[3:ingest_stop]:
        service.add_event(event)

    original = service.snapshot
    calls = 0

    def flaky(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise StatsRequestError("transient failure")
        return original(*args, **kwargs)

    service.snapshot = flaky
    failed = fixture_events[3]  # pass at 1200 ms
    with pytest.raises(StatsRequestError, match="transient"):
        scheduler.on_event(failed)
    assert scheduler.last_refresh_seq is None
    assert scheduler.last_refresh_ms is None

    later_event = fixture_events[later_index]
    later = _call(scheduler, later_event)
    retry = (None, None)
    if not any(
        document["as_of_seq"] == failed["seq"] for document in _emitted(later)
    ):
        retry = _call(scheduler, failed)
    documents = _emitted(later, retry)

    # The failed event was delivered in order and its failure was transient, so it
    # must be emitted at some point; returning [] from every later call is the bug.
    assert any(document["as_of_seq"] == failed["seq"] for document in documents), (
        "event seq 4 failed its refresh and was later treated as a replay: no "
        "document as of seq 4 was emitted"
    )
    if later[1] is None:
        assert any(
            document["as_of_seq"] == later_event["seq"] for document in documents
        ), "the later event was silently dropped after the failed refresh"
    assert contracts.check_snapshots(documents, service.events) == []


def test_an_unprocessed_lower_seq_event_is_not_treated_as_a_replay(fixture_events):
    service = StatsService(fixture_events[:3])
    scheduler = StandingScheduler(service, start_after_seq=3)
    for event in fixture_events[3:6]:
        service.add_event(event)

    first = _call(scheduler, fixture_events[3])  # seq 4
    assert first[1] is None
    assert first[0] and first[0][0]["as_of_seq"] == 4

    skipped = _call(scheduler, fixture_events[5])  # seq 6, seq 5 never delivered
    late = _call(scheduler, fixture_events[4])  # seq 5, first delivery
    documents = _emitted(first, skipped, late)

    # A higher-seq event that was accepted must not be silently dropped either.
    if skipped[1] is None:
        assert any(document["as_of_seq"] == 6 for document in documents), (
            "event seq 6 was accepted but produced no document and no error"
        )
    # seq 5 must be emitted somewhere, or the call that first delivered it must
    # refuse loudly. Returning [] without ever emitting seq 5 is the silent drop.
    assert any(document["as_of_seq"] == 5 for document in documents) or late[1] is not None, (
        "event seq 5 was never processed, but the scheduler treated it as a replay and "
        "returned no documents and no error"
    )
    assert contracts.check_snapshots(documents, service.events) == []


def test_default_start_after_seq_does_not_silently_skip_preloaded_events(fixture_events):
    service = StatsService(fixture_events[:6])
    try:
        scheduler = StandingScheduler(service)
    except ValueError:
        # Requiring an explicit resume cursor for a non-empty service is a safe
        # contract: the caller cannot accidentally skip unprocessed events.
        return

    result = _call(scheduler, fixture_events[3])  # seq 4, a pass at 1200 ms
    assert result[1] is not None or any(
        document["as_of_seq"] == 4 for document in (result[0] or [])
    ), (
        "the default start_after_seq treated seq 4 as a replay even though this "
        "scheduler never processed it; a runner that preloads a stream and replays "
        "it would silently publish no snapshots"
    )


def test_explicit_resume_cursor_processes_the_unprocessed_tail(fixture_events):
    service = StatsService(fixture_events[:6])
    scheduler = StandingScheduler(service, start_after_seq=3)
    assert scheduler.next_seq == 4

    documents: list[dict] = []
    for event in fixture_events[3:6]:  # seq 4, 5 and 6, all non-frame
        documents.extend(scheduler.on_event(event))
    assert [document["as_of_seq"] for document in documents] == [4, 5, 6]
    assert scheduler.next_seq == 7
    assert contracts.check_snapshots(documents, service.events) == []


def test_replaying_processed_events_after_a_resume_cursor_is_a_no_op(fixture_events):
    service = StatsService(fixture_events[:6])
    scheduler = StandingScheduler(service, start_after_seq=3)
    assert [document["as_of_seq"] for document in scheduler.on_event(fixture_events[3])] == [4]

    # seq 1-3 were skipped by the cursor and seq 4 was just processed: all replays.
    for event in fixture_events[:4]:
        assert scheduler.on_event(event) == []
    assert scheduler.next_seq == 5
    assert [document["as_of_seq"] for document in scheduler.on_event(fixture_events[4])] == [5]


@pytest.mark.parametrize("value", [-1, True, 1.5, 7, "3"])
def test_start_after_seq_must_be_a_valid_cursor(fixture_events, value):
    with pytest.raises(ValueError, match="start_after_seq"):
        StandingScheduler(StatsService(fixture_events[:6]), start_after_seq=value)


def test_a_failure_inside_a_catch_up_batch_does_not_lose_earlier_documents(
    fixture_events,
):
    service = StatsService(fixture_events[:6])
    scheduler = StandingScheduler(service, start_after_seq=3)  # next expected is seq 4
    original = service.snapshot
    calls = 0

    def flaky(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise StatsRequestError("transient")
        return original(*args, **kwargs)

    service.snapshot = flaky
    first = _call(scheduler, fixture_events[5])  # seq 6: catch up seq 4, 5 and 6
    assert first[1] is not None

    service.snapshot = original
    retry = _call(scheduler, fixture_events[5])
    documents = _emitted(first, retry)
    assert [document["as_of_seq"] for document in documents] == [4, 5, 6], (
        "seq 4 was built before seq 5 failed; the retry started at seq 5 and never "
        "returned the seq 4 document"
    )
    assert contracts.check_snapshots(documents, service.events) == []


def test_a_failed_forced_frame_is_retried_with_force(fixture_events):
    service = StatsService(fixture_events[:10])
    scheduler = StandingScheduler(service, start_after_seq=8)  # next expected is seq 9
    original = service.snapshot
    calls = 0

    def flaky(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise StatsRequestError("forced frame failure")
        return original(*args, **kwargs)

    service.snapshot = flaky
    first = _call(scheduler, fixture_events[9])  # seq 10 frame: catch up seq 9 and 10
    assert first[1] is not None

    service.snapshot = original
    retry = _call(scheduler, fixture_events[9])
    documents = _emitted(first, retry)
    assert any(document["as_of_seq"] == 10 for document in documents), (
        "seq 10 was the forced resume point; its build failed and the retry treated "
        "it as a normal, not-due frame, so the resume snapshot was lost"
    )


def test_catch_up_documents_are_ordered_and_unique(fixture_events):
    service = StatsService(fixture_events[:10])
    scheduler = StandingScheduler(service, start_after_seq=3)
    documents = scheduler.on_event(fixture_events[9])  # seq 10 frame, gap seq 4-10

    assert [document["as_of_seq"] for document in documents] == [4, 5, 6, 7, 8, 9, 10]
    assert len({document["snapshot_id"] for document in documents}) == len(documents)
    assert contracts.check_snapshots(documents, service.events) == []


def test_a_service_that_grows_between_calls_is_caught_up(fixture_events):
    service = StatsService(fixture_events[:5])
    scheduler = StandingScheduler(service, start_after_seq=3)
    assert [document["as_of_seq"] for document in scheduler.on_event(fixture_events[3])] == [4]

    service.add_event(fixture_events[5])  # seq 6
    assert [document["as_of_seq"] for document in scheduler.on_event(fixture_events[5])] == [5, 6]
    assert scheduler.next_seq == 7


def test_resume_cursor_does_not_replay_already_published_events(fixture_events):
    service = StatsService(fixture_events[:6])
    first = StandingScheduler(service, start_after_seq=3)
    published = first.on_event(fixture_events[3])  # seq 4
    assert [document["as_of_seq"] for document in published] == [4]

    restarted = StandingScheduler(service, start_after_seq=4)
    assert restarted.next_seq == 5
    assert restarted.on_event(fixture_events[3]) == []  # seq 4 is a true replay
    later = restarted.on_event(fixture_events[4])  # seq 5
    assert [document["as_of_seq"] for document in later] == [5]
    assert {document["snapshot_id"] for document in published}.isdisjoint(
        document["snapshot_id"] for document in later
    )


def test_forced_frame_catch_up_keeps_the_30s_cadence(fixture_events):
    events = _frames_at(fixture_events, range(1000, 77_001, 1000))
    service = StatsService(events)
    scheduler = StandingScheduler(service, start_after_seq=3)

    first = scheduler.on_event(events[19])  # seq 20 at 17,000 ms, forced resume point
    assert [document["as_of_seq"] for document in first] == [4, 20]
    second = scheduler.on_event(events[49])  # seq 50 at 47,000 ms, exactly 30 s later
    assert [document["as_of_seq"] for document in second] == [50]
    third = scheduler.on_event(events[79])  # seq 80 at 77,000 ms, exactly 30 s later
    assert [document["as_of_seq"] for document in third] == [80]
    assert contracts.check_snapshots(first + second + third, service.events) == []
