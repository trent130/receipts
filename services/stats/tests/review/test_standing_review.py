"""Review tests for task 3, requirements 1.1 and 2.1.

Three behaviours the lane suite does not pin:

* the required metric set is read back from ``STANDING_TEAM_METRICS``, so a wrong
  constant passes every lane test (drop ``control_index`` or add ``goals`` and the
  lane file still reports 16 passed);
* the fixture has no ``period_start`` after kick-off, no final ``period_end`` and no
  ``card``/``foul``/``substitution``, so a scheduler that skips any of those
  non-frame types still passes the lane file;
* an event with a lower seq than the last processed one is treated as a replay even
  when it was never processed. A failed refresh followed by the next event, or an
  out-of-order delivery, therefore drops the earlier snapshot silently.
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
    scheduler = StandingScheduler(service)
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


def test_standing_snapshot_carries_exactly_the_required_team_metrics(fixture_events):
    service = StatsService(fixture_events[:3])
    scheduler = StandingScheduler(service)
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
    scheduler = StandingScheduler(service)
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
    scheduler = StandingScheduler(service)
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
