"""Task 6 review: the event-bus runner (requirements 1.1 and 3.2).

The tests that fail on the reviewed commit pin crash-recovery and boundary-validation
defects. The passing tests pin the parts of the runner contract the lane suite does not
cover directly: generator-stream output, bus ordering, duplicate delivery, fail-closed
input handling and the two recovery paths that already work.
"""

from __future__ import annotations

import copy
import json
import math

import pytest
import validate as contracts
from stats import (
    STANDING_TEAM_METRICS,
    StatsDocumentError,
    StatsRunner,
    StatsRunnerError,
    ThresholdConfig,
    run_local,
)
from support import MATCH_ID, VALID, load_json

from receipts_common.bus import LocalEventBus
from receipts_common.io import ContractViolation, ValidatingWriter
from receipts_common.store import MemoryStore


# --------------------------------------------------------------------------- helpers
def load_store() -> MemoryStore:
    store = MemoryStore()
    for kind in ("claims", "verdicts"):
        for document in load_json(VALID / f"{kind}.json"):
            store.append(kind, document)
    return store


def publish_events(bus: LocalEventBus, events) -> None:
    writer = ValidatingWriter()
    for event in events:
        writer.publish(bus, "events", event["match_id"], event)


def player(
    player_id: str,
    *,
    x: float = 10.0,
    y: float = 10.0,
    speed_kmh: float = 0.0,
) -> dict:
    return {"player_id": player_id, "x": x, "y": y, "speed_kmh": speed_kmh}


def frame_events(fixture_events, frames) -> list[dict]:
    events = [copy.deepcopy(fixture_events[index]) for index in range(3)]
    for index, (match_time_ms, players) in enumerate(frames, start=1):
        seq = len(events) + 1
        frame = copy.deepcopy(fixture_events[9])
        frame.update(seq=seq, event_id=f"ev_{seq:07d}", match_time_ms=match_time_ms)
        frame["payload"] = {
            "frame_index": index,
            "ball": {"x": 50.0, "y": 34.0, "z": 0.1, "speed_kmh": 0.0},
            "players": players,
        }
        events.append(frame)
    return events


def snapshot_documents(bus: LocalEventBus) -> list[dict]:
    return [
        record.doc
        for record in bus.records("snapshots")
        if record.doc.get("type") != "threshold"
    ]


def threshold_notices(bus: LocalEventBus) -> list[dict]:
    return [
        record.doc
        for record in bus.records("snapshots")
        if record.doc.get("type") == "threshold"
    ]


def is_standing_team_snapshot(document: dict) -> bool:
    entities = document.get("entities")
    if not isinstance(entities, list) or len(entities) != 2:
        return False
    return all(
        entity.get("subject", {}).get("entity_type") == "team"
        and set(entity.get("metrics", {})) == set(STANDING_TEAM_METRICS)
        for entity in entities
    )


class FailingStore:
    """A store wrapper that injects a failure for one selected append."""

    def __init__(self, inner: MemoryStore, fail) -> None:
        self.inner = inner
        self.fail = fail

    def append(self, kind: str, document: dict):
        if self.fail is not None and self.fail(kind, document):
            raise RuntimeError("injected store failure")
        return self.inner.append(kind, document)

    def list_documents(self, kind: str, match_id: str | None = None):
        return self.inner.list_documents(kind, match_id)

    def latest_verdict(self, claim_id: str):
        return self.inner.latest_verdict(claim_id)

    def eligible_claims(self, match_id: str, as_of_seq: int):
        return self.inner.eligible_claims(match_id, as_of_seq)


class FailingBus(LocalEventBus):
    """A local bus that injects a failure for one selected publish."""

    def __init__(self, fail) -> None:
        super().__init__()
        self.fail = fail

    def publish(self, topic: str, key: str, document: dict):
        if self.fail is not None and self.fail(topic, document):
            raise RuntimeError("injected publish failure")
        return super().publish(topic, key, document)


class RecordingBus(LocalEventBus):
    """A local bus that keeps the cross-topic publish order for assertions."""

    def __init__(self) -> None:
        super().__init__()
        self.order: list[tuple[str, dict]] = []

    def publish(self, topic: str, key: str, document: dict):
        self.order.append((topic, copy.deepcopy(document)))
        return super().publish(topic, key, document)


def short_generator_stream(seed: int) -> list[dict]:
    """A deterministic generator stream cut to one minute of match time."""
    from generator.simulation import generate_match

    return [
        event
        for event in generate_match(seed, minutes=2, tracking_hz=1)
        if event["match_time_ms"] <= 60_000
    ]


# ------------------------------------------------------- passing contract coverage
def test_generator_stream_local_run_is_valid_and_deterministic():
    first_events = short_generator_stream(101)
    second_events = short_generator_stream(101)

    first_bus = LocalEventBus()
    first_store = MemoryStore()
    first = run_local(
        first_events,
        bus=first_bus,
        store=first_store,
        group="stats-generator-review-a",
    )
    second_bus = LocalEventBus()
    second_store = MemoryStore()
    run_local(
        second_events,
        bus=second_bus,
        store=second_store,
        group="stats-generator-review-b",
    )

    first_records = [record.doc for record in first_bus.records("snapshots")]
    second_records = [record.doc for record in second_bus.records("snapshots")]
    assert first_records
    assert json.dumps(first_records, sort_keys=True) == json.dumps(
        second_records, sort_keys=True
    )
    assert json.dumps(
        [record.doc for record in first_bus.records("matchstate")], sort_keys=True
    ) == json.dumps(
        [record.doc for record in second_bus.records("matchstate")], sort_keys=True
    )

    snapshots = snapshot_documents(first_bus)
    assert snapshots
    assert all(contracts.validate_snapshot(document) == [] for document in snapshots)
    assert contracts.check_snapshots(snapshots, first_events) == []
    assert first_store.list_documents("snapshots") == snapshots
    assert first.published_snapshots == len(snapshots)

    notices = threshold_notices(first_bus)
    assert notices
    for notice in notices:
        index = first_records.index(notice)
        assert index > 0
        cited = first_records[index - 1]
        assert cited["snapshot_id"] == notice["snapshot_id"]
        assert cited["as_of_seq"] == notice["seq"]
        assert cited["window"]["to_ms"] == notice["match_time_ms"]
        assert cited["entities"][0]["metrics"][notice["snapshot_metric"]] == notice[
            "observed"
        ]
    assert first.threshold_notices == len(notices)


def test_match_state_is_published_after_its_whole_match_snapshot_and_both_are_stored(
    fixture_events,
):
    bus = RecordingBus()
    store = load_store()
    publish_events(bus, fixture_events)
    runner = StatsRunner(bus, store, group="stats-state-order-review")
    runner.run_until_idle(timeout=0)

    state_records = bus.records("matchstate")
    assert len(state_records) == 1
    state = state_records[0].doc
    snapshot_records = [
        record
        for record in bus.records("snapshots")
        if record.doc.get("snapshot_id") == state["snapshot_id"]
    ]
    assert len(snapshot_records) == 1
    published = [
        (topic, document)
        for topic, document in bus.order
        if topic in ("snapshots", "matchstate")
    ]
    snapshot_index = next(
        index
        for index, (topic, document) in enumerate(published)
        if topic == "snapshots" and document.get("snapshot_id") == state["snapshot_id"]
    )
    state_index = next(
        index
        for index, (topic, document) in enumerate(published)
        if topic == "matchstate" and document["as_of_seq"] == state["as_of_seq"]
    )
    assert snapshot_index < state_index
    assert store.list_documents("matchstate") == [state]
    assert state["snapshot_id"] in {
        document["snapshot_id"] for document in store.list_documents("snapshots")
    }
    assert contracts.check_match_state(
        state,
        fixture_events,
        store.list_documents("claims", MATCH_ID),
        store.list_documents("verdicts", MATCH_ID),
        snapshot_documents(bus),
    ) == []


def test_duplicate_event_is_idempotent_and_conflicting_replay_fails_closed(
    fixture_events,
):
    bus = LocalEventBus()
    store = load_store()
    publish_events(bus, fixture_events)
    runner = StatsRunner(bus, store, group="stats-duplicate-review")
    runner.run_until_idle(timeout=0)

    snapshots = [record.doc for record in bus.records("snapshots")]
    states = [record.doc for record in bus.records("matchstate")]
    events = store.list_documents("events")

    ValidatingWriter().publish(
        bus, "events", MATCH_ID, copy.deepcopy(fixture_events[-1])
    )
    assert runner.run_once(timeout=0) is True
    assert [record.doc for record in bus.records("snapshots")] == snapshots
    assert [record.doc for record in bus.records("matchstate")] == states
    assert store.list_documents("events") == events

    changed = copy.deepcopy(fixture_events[-1])
    changed["emitted_at"] = "2026-10-14T09:48:00.000Z"
    ValidatingWriter().publish(bus, "events", MATCH_ID, changed)
    with pytest.raises(StatsRunnerError, match="differs from the already-ingested"):
        runner.run_once(timeout=0)
    assert store.list_documents("events") == events


def test_bus_record_key_must_match_the_event_match_id(fixture_events):
    bus = LocalEventBus()
    store = MemoryStore()
    bus.publish("events", "some-other-key", copy.deepcopy(fixture_events[0]))

    runner = StatsRunner(bus, store, group="stats-key-review")
    with pytest.raises(StatsRunnerError, match="bus record key"):
        runner.run_once(timeout=0)
    assert store.list_documents("events") == []


def test_invalid_event_fails_closed_without_storing_or_publishing(fixture_events):
    bus = LocalEventBus()
    store = MemoryStore()
    invalid = copy.deepcopy(fixture_events[0])
    invalid.pop("schema_version")
    bus.publish("events", MATCH_ID, invalid)

    runner = StatsRunner(bus, store, group="stats-invalid-review")
    with pytest.raises(ContractViolation):
        runner.run_once(timeout=0)
    assert store.list_documents("events") == []
    assert bus.records("snapshots") == []
    assert bus.records("matchstate") == []


def test_gap_fails_closed_without_storing_or_publishing(fixture_events):
    bus = LocalEventBus()
    store = MemoryStore()
    ValidatingWriter().publish(bus, "events", MATCH_ID, fixture_events[1])

    runner = StatsRunner(bus, store, group="stats-gap-review")
    with pytest.raises(StatsRunnerError, match="not the next event"):
        runner.run_once(timeout=0)
    assert store.list_documents("events") == []
    assert bus.records("snapshots") == []


def test_restart_recovers_standing_snapshots_when_none_were_stored(fixture_events):
    bus = LocalEventBus()
    inner = MemoryStore()
    store = FailingStore(
        inner,
        lambda kind, document: kind == "snapshots"
        and document.get("as_of_seq") == 5,
    )
    events = fixture_events[:5]
    publish_events(bus, events)

    runner = StatsRunner(bus, store, group="stats-standing-recovery-review")
    with pytest.raises(RuntimeError, match="injected store failure"):
        runner.run_until_idle(timeout=0)
    assert not [
        document
        for document in inner.list_documents("snapshots")
        if document.get("as_of_seq") == 5
    ]

    store.fail = None
    restarted = StatsRunner(bus, inner, group="stats-standing-recovery-review")
    restarted.run_until_idle(timeout=0)

    at_seq_5 = [
        document
        for document in inner.list_documents("snapshots")
        if document.get("as_of_seq") == 5
    ]
    assert len(at_seq_5) == 1
    assert at_seq_5[0]["window"] == {"from_ms": 0, "to_ms": 3400}
    assert is_standing_team_snapshot(at_seq_5[0])


def test_restart_recovers_match_state_when_the_state_store_failed(fixture_events):
    bus = LocalEventBus()
    inner = MemoryStore()
    store = FailingStore(inner, lambda kind, document: kind == "matchstate")
    publish_events(bus, fixture_events)

    runner = StatsRunner(bus, store, group="stats-state-recovery-review")
    with pytest.raises(RuntimeError, match="injected store failure"):
        runner.run_until_idle(timeout=0)
    assert inner.list_documents("matchstate") == []

    store.fail = None
    restarted = StatsRunner(bus, inner, group="stats-state-recovery-review")
    restarted.run_until_idle(timeout=0)

    states = inner.list_documents("matchstate")
    assert [state["as_of_seq"] for state in states] == [16]
    assert [record.doc for record in bus.records("matchstate")] == states


def test_restart_continues_snapshot_ids_and_cooldowns_without_republishing(
    fixture_events,
):
    first_events = frame_events(
        fixture_events, [(200, [player("p_205", speed_kmh=35.0)])]
    )
    bus = LocalEventBus()
    store = MemoryStore()
    config = ThresholdConfig(speed_kmh=30.0, distance_km=999.0)
    run_local(
        first_events,
        bus=bus,
        store=store,
        group="stats-restart-continuation-review",
        threshold_config=config,
    )
    first_snapshots = [record.doc for record in bus.records("snapshots")]
    first_ids = [document["snapshot_id"] for document in store.list_documents("snapshots")]
    assert threshold_notices(bus)
    assert first_ids

    second_frame = frame_events(
        fixture_events,
        [
            (200, [player("p_205", speed_kmh=35.0)]),
            (1000, [player("p_205", speed_kmh=35.0)]),
        ],
    )[-1]
    ValidatingWriter().publish(bus, "events", MATCH_ID, second_frame)
    restarted = StatsRunner(
        bus, store, group="stats-restart-continuation-review", threshold_config=config
    )
    assert restarted.run_until_idle(timeout=0) == 1
    assert [record.doc for record in bus.records("snapshots")] == first_snapshots
    assert restarted.detector.last_fire_ms("p_205", "speed_kmh") == 200

    third_frame = frame_events(
        fixture_events,
        [
            (200, [player("p_205", speed_kmh=35.0)]),
            (1000, [player("p_205", speed_kmh=35.0)]),
            (60_200, [player("p_205", speed_kmh=35.0)]),
        ],
    )[-1]
    ValidatingWriter().publish(bus, "events", MATCH_ID, third_frame)
    third = StatsRunner(
        bus, store, group="stats-restart-continuation-review", threshold_config=config
    )
    assert third.run_until_idle(timeout=0) == 1
    new_notices = threshold_notices(bus)
    assert len(new_notices) == 2
    assert new_notices[0] != new_notices[1]
    new_ids = [document["snapshot_id"] for document in store.list_documents("snapshots")]
    assert len(new_ids) == len(set(new_ids))
    assert int(new_ids[-1][5:]) > int(first_ids[-1][5:])
    assert third.detector.last_fire_ms("p_205", "speed_kmh") == 60_200


# ------------------------------------------------------------ failing: F1 (recovery)
def test_restart_recovers_the_missing_standing_whole_match_snapshot(fixture_events):
    bus = LocalEventBus()
    inner = MemoryStore()

    def fail_whole_match_standing(kind: str, document: dict) -> bool:
        return (
            kind == "snapshots"
            and document.get("as_of_seq") == 16
            and document.get("window") == {"from_ms": 0, "to_ms": 2_820_000}
            and is_standing_team_snapshot(document)
        )

    store = FailingStore(inner, fail_whole_match_standing)
    publish_events(bus, fixture_events)

    runner = StatsRunner(bus, store, group="stats-standing-sibling-review")
    with pytest.raises(RuntimeError, match="injected store failure"):
        runner.run_until_idle(timeout=0)
    stored_at_16 = [
        document
        for document in inner.list_documents("snapshots")
        if document.get("as_of_seq") == 16
    ]
    assert any(
        document["window"] == {"from_ms": 2_520_000, "to_ms": 2_820_000}
        and is_standing_team_snapshot(document)
        for document in stored_at_16
    )
    assert not any(
        document["window"] == {"from_ms": 0, "to_ms": 2_820_000}
        and is_standing_team_snapshot(document)
        for document in stored_at_16
    )

    store.fail = None
    restarted = StatsRunner(bus, inner, group="stats-standing-sibling-review")
    restarted.run_until_idle(timeout=0)

    at_seq_16 = [
        document
        for document in inner.list_documents("snapshots")
        if document.get("as_of_seq") == 16
    ]
    assert any(
        document["window"] == {"from_ms": 0, "to_ms": 2_820_000}
        and is_standing_team_snapshot(document)
        for document in at_seq_16
    ), "the standing whole-match snapshot at seq 16 was stored by neither run"


# ------------------------------------------------------------ failing: F2 (threshold)
def test_restart_recovers_a_threshold_fire_lost_before_its_snapshot_was_stored(
    fixture_events,
):
    events = frame_events(
        fixture_events, [(200, [player("p_205", speed_kmh=35.0)])]
    )
    bus = LocalEventBus()
    inner = MemoryStore()
    store = FailingStore(
        inner,
        lambda kind, document: kind == "snapshots"
        and document.get("as_of_seq") == 4,
    )
    publish_events(bus, events)
    config = ThresholdConfig(speed_kmh=30.0, distance_km=999.0)

    runner = StatsRunner(
        bus, store, group="stats-threshold-fire-review", threshold_config=config
    )
    with pytest.raises(RuntimeError, match="injected store failure"):
        runner.run_until_idle(timeout=0)
    assert inner.list_documents("snapshots") == []
    assert threshold_notices(bus) == []

    store.fail = None
    restarted = StatsRunner(
        bus, inner, group="stats-threshold-fire-review", threshold_config=config
    )
    restarted.run_until_idle(timeout=0)

    notices = threshold_notices(bus)
    assert len(notices) == 1, "the threshold fire at seq 4 was lost on restart"
    assert notices[0]["player_id"] == "p_205"
    assert notices[0]["metric"] == "speed_kmh"
    assert notices[0]["match_time_ms"] == 200
    assert any(
        document["snapshot_id"] == notices[0]["snapshot_id"]
        for document in inner.list_documents("snapshots")
    )


# ------------------------------------------------------------ failing: F3 (notice)
def test_restart_republishes_a_threshold_notice_whose_snapshot_was_stored(
    fixture_events,
):
    events = frame_events(
        fixture_events, [(200, [player("p_205", speed_kmh=35.0)])]
    )
    bus = FailingBus(
        lambda topic, document: topic == "snapshots"
        and document.get("type") == "threshold"
    )
    store = MemoryStore()
    publish_events(bus, events)
    config = ThresholdConfig(speed_kmh=30.0, distance_km=999.0)

    runner = StatsRunner(
        bus, store, group="stats-threshold-notice-review", threshold_config=config
    )
    with pytest.raises(RuntimeError, match="injected publish failure"):
        runner.run_until_idle(timeout=0)
    stored = store.list_documents("snapshots")
    assert len(stored) == 1
    assert threshold_notices(bus) == []

    bus.fail = None
    restarted = StatsRunner(
        bus, store, group="stats-threshold-notice-review", threshold_config=config
    )
    restarted.run_until_idle(timeout=0)

    notices = threshold_notices(bus)
    assert len(notices) == 1, "the threshold notice for the stored snapshot was lost"
    assert notices[0]["snapshot_id"] == stored[0]["snapshot_id"]
    assert notices[0]["player_id"] == "p_205"
    assert notices[0]["match_time_ms"] == 200


# ------------------------------------------------------------ failing: F4 (multi-match)
def test_two_runners_share_one_bus_without_consuming_each_others_events():
    first_events = short_generator_stream(101)
    second_events = short_generator_stream(202)
    first_match = first_events[0]["match_id"]
    second_match = second_events[0]["match_id"]
    assert first_match != second_match

    bus = LocalEventBus()
    publish_events(bus, first_events)
    publish_events(bus, second_events)
    first_store = MemoryStore()
    second_store = MemoryStore()
    first = StatsRunner(
        bus, first_store, group="stats-multi-match-a", match_id=first_match
    )
    second = StatsRunner(
        bus, second_store, group="stats-multi-match-b", match_id=second_match
    )

    first.run_until_idle(timeout=0)
    second.run_until_idle(timeout=0)

    assert first.last_processed_seq == len(first_events)
    assert second.last_processed_seq == len(second_events)
    assert first_store.list_documents("events") == first_events
    assert second_store.list_documents("events") == second_events
    snapshots = [record.doc for record in bus.records("snapshots")]
    assert {document["match_id"] for document in snapshots} == {
        first_match,
        second_match,
    }
    assert all(contracts.validate_snapshot(document) == [] for document in snapshots)
    states = [record.doc for record in bus.records("matchstate")]
    assert all(state["match_id"] in {first_match, second_match} for state in states)


# ------------------------------------------------------------ failing: F5 (NaN restore)
def test_nan_metric_in_a_stored_snapshot_is_rejected_on_restart(fixture_events):
    bus = LocalEventBus()
    store = MemoryStore()
    run_local(fixture_events, bus=bus, store=store, group="stats-nan-review")
    documents = store.list_documents("snapshots")
    assert documents

    poisoned = copy.deepcopy(documents[0])
    poisoned["snapshot_id"] = "snap_0000999"
    poisoned["window"] = {"from_ms": 1, "to_ms": poisoned["window"]["to_ms"]}
    for entity in poisoned["entities"]:
        for metric in entity["metrics"]:
            entity["metrics"][metric] = math.nan
    store.append("snapshots", poisoned)

    with pytest.raises((StatsDocumentError, StatsRunnerError)):
        StatsRunner(bus, store, group="stats-nan-review-restart")


# ------------------------------------------------------------ failing: F6 (notice shape)
def _runner_with_speed_fire(fixture_events):
    events = frame_events(
        fixture_events, [(200, [player("p_205", speed_kmh=35.0)])]
    )
    bus = LocalEventBus()
    store = MemoryStore()
    runner = run_local(
        events,
        bus=bus,
        store=store,
        group="stats-notice-envelope-review",
        threshold_config=ThresholdConfig(speed_kmh=30.0, distance_km=999.0),
    )
    notice = threshold_notices(bus)[0]
    return runner, bus, notice


@pytest.mark.parametrize(
    "field,value",
    [("seq", 999), ("match_time_ms", 999_999), ("threshold", 1.0)],
)
def test_threshold_notice_envelope_must_match_the_cited_snapshot_and_config(
    fixture_events, field, value
):
    runner, bus, notice = _runner_with_speed_fire(fixture_events)
    bad = dict(notice)
    bad[field] = value

    with pytest.raises(StatsRunnerError):
        runner._enqueue_notice(bad)
        runner.flush()
    assert all(
        document != bad for document in threshold_notices(bus)
    ), f"a notice with {field}={value!r} was published"


# ------------------------------------------------------- failing: F7 (stored state)
def test_stored_match_state_is_semantically_revalidated_on_restart(fixture_events):
    bus = LocalEventBus()
    store = load_store()
    publish_events(bus, fixture_events)
    StatsRunner(bus, store, group="stats-stored-state-review").run_until_idle(
        timeout=0
    )
    state = store.list_documents("matchstate")[0]
    corrupted = copy.deepcopy(state)
    corrupted["score"][0]["goals"] = 2
    assert contracts.validate_match_state(corrupted) == []
    store._docs["matchstate"] = [corrupted]

    second_bus = LocalEventBus()
    publish_events(second_bus, fixture_events)
    with pytest.raises((StatsDocumentError, StatsRunnerError)):
        restarted = StatsRunner(
            second_bus, store, group="stats-stored-state-review-restart"
        )
        restarted.run_until_idle(timeout=0)


# ------------------------------------------------- failing: F8 (publish recovery)
def test_restart_republishes_a_stored_match_state_whose_publish_failed(fixture_events):
    bus = FailingBus(lambda topic, document: topic == "matchstate")
    store = load_store()
    publish_events(bus, fixture_events)

    runner = StatsRunner(bus, store, group="stats-state-publish-review")
    with pytest.raises(RuntimeError, match="injected publish failure"):
        runner.run_until_idle(timeout=0)
    states = store.list_documents("matchstate")
    assert [state["as_of_seq"] for state in states] == [16]
    assert bus.records("matchstate") == []

    bus.fail = None
    restarted = StatsRunner(bus, store, group="stats-state-publish-review")
    restarted.run_until_idle(timeout=0)

    assert [record.doc for record in bus.records("matchstate")] == states, (
        "the stored match state was never republished after its publish failed"
    )
