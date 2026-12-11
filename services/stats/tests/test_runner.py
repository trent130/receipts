"""Task 6: the event-bus runner (requirements 1.1 and 3.2)."""

from __future__ import annotations

import copy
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


class FailingStore:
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
    def __init__(self, fail) -> None:
        super().__init__()
        self.fail = fail

    def publish(self, topic: str, key: str, document: dict):
        if self.fail is not None and self.fail(topic, document):
            raise RuntimeError("injected publish failure")
        return super().publish(topic, key, document)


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


def test_runner_publishes_standing_snapshots_and_match_state(fixture_events):
    bus = LocalEventBus()
    store = load_store()
    publish_events(bus, fixture_events)

    runner = StatsRunner(bus, store, group="stats-runner-test")
    assert runner.run_until_idle(timeout=0) == len(fixture_events)
    assert runner.last_processed_seq == 16
    assert runner.processed_records == len(fixture_events)

    snapshots = [record.doc for record in bus.records("snapshots")]
    states = [record.doc for record in bus.records("matchstate")]
    assert len(states) == 1
    state = states[0]
    assert state["match_id"] == MATCH_ID
    assert state["as_of_seq"] == 16
    assert state["status"] == "half_time"
    assert state["score"] == [
        {"team_id": "t_ngt", "goals": 1},
        {"team_id": "t_ald", "goals": 0},
    ]
    assert contracts.validate_match_state(state) == []
    assert contracts.check_match_state(
        state,
        fixture_events,
        load_json(VALID / "claims.json"),
        load_json(VALID / "verdicts.json"),
        snapshots,
    ) == []

    assert snapshots
    for snapshot in snapshots:
        assert contracts.validate_snapshot(snapshot) == []
    assert contracts.check_snapshots(snapshots, fixture_events) == []
    assert any(snapshot["snapshot_id"] == state["snapshot_id"] for snapshot in snapshots)

    assert store.list_documents("events") == fixture_events
    assert store.list_documents("snapshots") == snapshots
    assert store.list_documents("matchstate") == states
    assert runner.published_snapshots == len(snapshots)
    assert runner.published_states == 1


def test_runner_restart_does_not_duplicate_stored_or_published_documents(fixture_events):
    bus = LocalEventBus()
    store = load_store()
    publish_events(bus, fixture_events)

    first = StatsRunner(bus, store, group="stats-restart-test")
    assert first.run_until_idle(timeout=0) == len(fixture_events)
    snapshot_records = [record.doc for record in bus.records("snapshots")]
    state_records = [record.doc for record in bus.records("matchstate")]

    second = StatsRunner(bus, store, group="stats-restart-test")
    assert second.run_until_idle(timeout=0) == 0
    assert [record.doc for record in bus.records("snapshots")] == snapshot_records
    assert [record.doc for record in bus.records("matchstate")] == state_records
    assert store.list_documents("snapshots") == snapshot_records
    assert store.list_documents("matchstate") == state_records
    assert second.last_processed_seq == len(fixture_events)


def test_runner_publishes_a_threshold_snapshot_and_notice_on_the_snapshots_topic(
    fixture_events,
):
    events = frame_events(
        fixture_events, [(200, [player("p_205", speed_kmh=35.0)])]
    )
    bus = LocalEventBus()
    store = MemoryStore()
    runner = run_local(
        events,
        bus=bus,
        store=store,
        group="stats-threshold-test",
        threshold_config=ThresholdConfig(speed_kmh=30.0, distance_km=999.0),
    )

    records = [record.doc for record in bus.records("snapshots")]
    notices = [document for document in records if document.get("type") == "threshold"]
    assert len(notices) == 1
    notice = notices[0]
    assert set(notice) == {
        "type",
        "match_id",
        "seq",
        "match_time_ms",
        "player_id",
        "metric",
        "snapshot_metric",
        "threshold",
        "observed",
        "snapshot_id",
    }
    assert notice["match_id"] == MATCH_ID
    assert notice["seq"] == 4
    assert notice["match_time_ms"] == 200
    assert notice["player_id"] == "p_205"
    assert notice["metric"] == "speed_kmh"
    assert notice["snapshot_metric"] == "top_speed_kmh"
    assert notice["threshold"] == 30.0
    assert notice["observed"] == 35.0

    stored = store.list_documents("snapshots")
    cited = next(
        snapshot
        for snapshot in stored
        if snapshot["snapshot_id"] == notice["snapshot_id"]
    )
    assert cited["entities"][0]["subject"] == {
        "entity_type": "player",
        "entity_id": "p_205",
    }
    assert cited["entities"][0]["metrics"]["top_speed_kmh"] == notice["observed"]
    assert contracts.validate_snapshot(cited) == []
    assert all(contracts.validate_snapshot(snapshot) == [] for snapshot in stored)
    assert contracts.check_snapshots(stored, events) == []
    assert runner.threshold_notices == 1
    assert runner.published_snapshots == len(stored)


def test_runner_restart_restores_the_threshold_cooldown(fixture_events):
    first_events = frame_events(
        fixture_events, [(200, [player("p_205", speed_kmh=35.0)])]
    )
    bus = LocalEventBus()
    store = MemoryStore()
    run_local(
        first_events,
        bus=bus,
        store=store,
        group="stats-threshold-restart",
        threshold_config=ThresholdConfig(speed_kmh=30.0, distance_km=999.0),
    )
    first_notices = [
        document
        for document in (record.doc for record in bus.records("snapshots"))
        if document.get("type") == "threshold"
    ]
    assert len(first_notices) == 1
    first_snapshot_count = len(bus.records("snapshots"))

    second_frame = frame_events(
        fixture_events,
        [
            (200, [player("p_205", speed_kmh=35.0)]),
            (1000, [player("p_205", speed_kmh=35.0)]),
        ],
    )[-1]
    ValidatingWriter().publish(bus, "events", MATCH_ID, second_frame)

    restarted = StatsRunner(
        bus,
        store,
        group="stats-threshold-restart",
        threshold_config=ThresholdConfig(speed_kmh=30.0, distance_km=999.0),
    )
    assert restarted.run_until_idle(timeout=0) == 1
    notices = [
        document
        for document in (record.doc for record in bus.records("snapshots"))
        if document.get("type") == "threshold"
    ]
    assert notices == first_notices
    assert len(bus.records("snapshots")) == first_snapshot_count
    assert restarted.detector.last_fire_ms("p_205", "speed_kmh") == 200

    # At exactly 60 s the cooldown is over and a new frame may fire again.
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
        bus,
        store,
        group="stats-threshold-restart",
        threshold_config=ThresholdConfig(speed_kmh=30.0, distance_km=999.0),
    )
    assert third.run_until_idle(timeout=0) == 1
    notices = [
        document
        for document in (record.doc for record in bus.records("snapshots"))
        if document.get("type") == "threshold"
    ]
    assert len(notices) == 2
    assert notices[0] != notices[1]
    assert int(notices[1]["snapshot_id"][5:]) > int(notices[0]["snapshot_id"][5:])
    assert third.detector.last_fire_ms("p_205", "speed_kmh") == 60_200


def test_runner_restart_restores_the_running_distance(fixture_events):
    first_events = frame_events(
        fixture_events,
        [
            (200, [player("p_205", x=10, speed_kmh=10)]),
            (400, [player("p_205", x=20, speed_kmh=10)]),
            (600, [player("p_205", x=30, speed_kmh=10)]),
        ],
    )
    bus = LocalEventBus()
    store = MemoryStore()
    run_local(
        first_events,
        bus=bus,
        store=store,
        group="stats-distance-restart",
        threshold_config=ThresholdConfig(speed_kmh=999.0, distance_km=0.03),
    )
    assert [
        document
        for document in (record.doc for record in bus.records("snapshots"))
        if document.get("type") == "threshold"
    ] == []

    fourth = frame_events(
        fixture_events,
        [
            (200, [player("p_205", x=10, speed_kmh=10)]),
            (400, [player("p_205", x=20, speed_kmh=10)]),
            (600, [player("p_205", x=30, speed_kmh=10)]),
            (800, [player("p_205", x=40, speed_kmh=10)]),
        ],
    )[-1]
    ValidatingWriter().publish(bus, "events", MATCH_ID, fourth)

    restarted = StatsRunner(
        bus,
        store,
        group="stats-distance-restart",
        threshold_config=ThresholdConfig(speed_kmh=999.0, distance_km=0.03),
    )
    assert restarted.run_until_idle(timeout=0) == 1
    notices = [
        document
        for document in (record.doc for record in bus.records("snapshots"))
        if document.get("type") == "threshold"
    ]
    assert len(notices) == 1
    assert notices[0]["metric"] == "distance_km"
    assert notices[0]["match_time_ms"] == 800
    assert notices[0]["observed"] == 0.03
    assert restarted.detector.last_fire_ms("p_205", "distance_km") == 800


def test_runner_fails_closed_on_an_invalid_event_without_storing_or_committing(
    fixture_events,
):
    bus = LocalEventBus()
    store = MemoryStore()
    invalid = copy.deepcopy(fixture_events[0])
    invalid.pop("schema_version")
    bus.publish("events", invalid["match_id"], invalid)

    runner = StatsRunner(bus, store, group="stats-invalid-test")
    with pytest.raises(ContractViolation):
        runner.run_once(timeout=0)
    assert store.list_documents("events") == []
    assert bus.records("snapshots") == []
    assert bus.records("matchstate") == []

    # The failed record was not committed, so a fresh runner sees it again.
    retry = StatsRunner(bus, store, group="stats-invalid-test")
    with pytest.raises(ContractViolation):
        retry.run_once(timeout=0)


def test_runner_fails_closed_on_a_gap_in_the_event_stream(fixture_events):
    bus = LocalEventBus()
    store = MemoryStore()
    ValidatingWriter().publish(bus, "events", MATCH_ID, fixture_events[1])

    runner = StatsRunner(bus, store, group="stats-gap-test")
    with pytest.raises(StatsRunnerError, match="not the next event"):
        runner.run_once(timeout=0)
    assert store.list_documents("events") == []


def test_runner_publishes_no_match_state_at_the_zero_time_kick_off(fixture_events):
    bus = LocalEventBus()
    store = MemoryStore()
    publish_events(bus, fixture_events[:3])
    runner = StatsRunner(bus, store, group="stats-zero-test")
    runner.run_until_idle(timeout=0)
    assert bus.records("matchstate") == []
    assert runner.published_states == 0


def test_runner_restart_rebuilds_a_missing_standing_sibling(fixture_events):
    bus = LocalEventBus()
    inner = MemoryStore()
    store = FailingStore(
        inner,
        lambda kind, document: kind == "snapshots"
        and document.get("as_of_seq") == 16
        and document.get("window") == {"from_ms": 0, "to_ms": 2_820_000}
        and is_standing_team_snapshot(document),
    )
    publish_events(bus, fixture_events)
    runner = StatsRunner(bus, store, group="stats-standing-sibling-test")
    with pytest.raises(RuntimeError, match="injected store failure"):
        runner.run_until_idle(timeout=0)

    store.fail = None
    restarted = StatsRunner(bus, inner, group="stats-standing-sibling-test")
    restarted.run_until_idle(timeout=0)
    assert any(
        document.get("as_of_seq") == 16
        and document.get("window") == {"from_ms": 0, "to_ms": 2_820_000}
        and is_standing_team_snapshot(document)
        for document in inner.list_documents("snapshots")
    )


def test_runner_uses_the_task_4_default_thresholds_without_extra_config(
    fixture_events,
):
    events = frame_events(
        fixture_events, [(200, [player("p_205", speed_kmh=35.0)])]
    )
    bus = LocalEventBus()
    store = MemoryStore()
    publish_events(bus, events)

    runner = StatsRunner(bus, store, group="stats-default-threshold-test")
    runner.run_until_idle(timeout=0)

    notices = threshold_notices(bus)
    assert [(notice["metric"], notice["threshold"], notice["observed"]) for notice in notices] == [
        ("speed_kmh", 30.0, 35.0)
    ]
    assert any(
        document["snapshot_id"] == notices[0]["snapshot_id"]
        for document in store.list_documents("snapshots")
    )


def test_runner_restart_keeps_an_existing_custom_threshold_notice(
    fixture_events,
):
    events = frame_events(
        fixture_events, [(200, [player("p_205", speed_kmh=35.0)])]
    )
    bus = LocalEventBus()
    store = MemoryStore()
    config = ThresholdConfig(speed_kmh=20.0, distance_km=999.0)
    run_local(
        events,
        bus=bus,
        store=store,
        group="stats-custom-threshold-restart",
        threshold_config=config,
    )
    original = threshold_notices(bus)
    assert len(original) == 1

    restarted = StatsRunner(
        bus,
        store,
        group="stats-custom-threshold-restart",
        threshold_config=config,
    )
    restarted.flush()
    assert threshold_notices(bus) == original


def test_runner_restart_recovers_a_threshold_fire_lost_before_its_snapshot(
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
    config = ThresholdConfig(speed_kmh=30.0, distance_km=999.0)
    publish_events(bus, events)
    runner = StatsRunner(
        bus, store, group="stats-threshold-fire-test", threshold_config=config
    )
    with pytest.raises(RuntimeError, match="injected store failure"):
        runner.run_until_idle(timeout=0)

    store.fail = None
    restarted = StatsRunner(
        bus, inner, group="stats-threshold-fire-test", threshold_config=config
    )
    restarted.run_until_idle(timeout=0)
    notices = threshold_notices(bus)
    assert len(notices) == 1
    assert notices[0]["match_time_ms"] == 200
    assert any(
        document["snapshot_id"] == notices[0]["snapshot_id"]
        for document in inner.list_documents("snapshots")
    )


def test_runner_restart_republishes_a_threshold_notice_whose_publish_failed(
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
    config = ThresholdConfig(speed_kmh=30.0, distance_km=999.0)
    publish_events(bus, events)
    runner = StatsRunner(
        bus, store, group="stats-threshold-notice-test", threshold_config=config
    )
    with pytest.raises(RuntimeError, match="injected publish failure"):
        runner.run_until_idle(timeout=0)
    assert threshold_notices(bus) == []

    bus.fail = None
    restarted = StatsRunner(
        bus, store, group="stats-threshold-notice-test", threshold_config=config
    )
    restarted.run_until_idle(timeout=0)
    notices = threshold_notices(bus)
    assert len(notices) == 1
    assert notices[0]["match_time_ms"] == 200


def test_runner_restart_rejects_a_non_finite_stored_snapshot(fixture_events):
    bus = LocalEventBus()
    store = MemoryStore()
    run_local(fixture_events, bus=bus, store=store, group="stats-nan-test")
    poisoned = copy.deepcopy(store.list_documents("snapshots")[0])
    poisoned["snapshot_id"] = "snap_0000999"
    for entity in poisoned["entities"]:
        for metric in entity["metrics"]:
            entity["metrics"][metric] = math.nan
    store.append("snapshots", poisoned)

    with pytest.raises(StatsDocumentError):
        StatsRunner(bus, store, group="stats-nan-test-restart")


@pytest.mark.parametrize(
    "field,value",
    [("seq", 999), ("match_time_ms", 999_999), ("threshold", 1.0)],
)
def test_runner_rejects_a_notice_that_does_not_match_its_snapshot(
    fixture_events, field, value
):
    events = frame_events(
        fixture_events, [(200, [player("p_205", speed_kmh=35.0)])]
    )
    bus = LocalEventBus()
    store = MemoryStore()
    runner = run_local(
        events,
        bus=bus,
        store=store,
        group="stats-notice-envelope-test",
        threshold_config=ThresholdConfig(speed_kmh=30.0, distance_km=999.0),
    )
    notice = threshold_notices(bus)[0]
    bad = dict(notice)
    bad[field] = value
    with pytest.raises(StatsRunnerError):
        runner._enqueue_notice(bad)
        runner.flush()
    assert all(document != bad for document in threshold_notices(bus))


def test_runner_restart_revalidates_a_stored_match_state(fixture_events):
    bus = LocalEventBus()
    store = load_store()
    publish_events(bus, fixture_events)
    StatsRunner(bus, store, group="stats-stored-state-test").run_until_idle(timeout=0)
    corrupted = copy.deepcopy(store.list_documents("matchstate")[0])
    corrupted["score"][0]["goals"] = 2
    store._docs["matchstate"] = [corrupted]

    second_bus = LocalEventBus()
    publish_events(second_bus, fixture_events)
    with pytest.raises(StatsDocumentError):
        StatsRunner(second_bus, store, group="stats-stored-state-test-restart")


def test_runner_restart_republishes_a_stored_match_state(fixture_events):
    bus = FailingBus(lambda topic, document: topic == "matchstate")
    store = load_store()
    publish_events(bus, fixture_events)
    runner = StatsRunner(bus, store, group="stats-state-publish-test")
    with pytest.raises(RuntimeError, match="injected publish failure"):
        runner.run_until_idle(timeout=0)
    states = store.list_documents("matchstate")
    assert bus.records("matchstate") == []

    bus.fail = None
    restarted = StatsRunner(bus, store, group="stats-state-publish-test")
    restarted.run_until_idle(timeout=0)
    assert [record.doc for record in bus.records("matchstate")] == states


def test_runner_adopts_the_first_event_match_id(fixture_events):
    runner = run_local(fixture_events, group="stats-match-id-test")
    assert runner.match_id == MATCH_ID
    assert runner.match_id == runner.service.match_id
