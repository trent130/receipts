"""Task 6 round 2 review: recovery identity, multi-match reconciliation and error paths.

The round-1 fixes are exercised by ``test_runner_review.py``. These tests cover the
recovery paths that file does not reach:

* a restarted service must return the stored id for an identical request even when
  the request contained a metric that ``stats_ref`` reports as undefined (the
  match-state whole-match snapshot omits ``ppda`` for one team). The cache seed key
  is built from the *emitted* metrics, so the request key is lost.
* ``_reconcile_bus`` compares stored ids with every record on the topic, not only
  this match's records. Snapshot ids restart at 1 per match, so another match's
  record suppresses a legitimate republish.
* two runners on one bus share the default consumer group. A restart of one match
  resumes after the other match's committed offset and silently skips its events.
* a raw ``StatsRunner`` does not run the threshold detector unless the caller opts
  in, so requirement 2.2 is not met by the default integration.
* a failure while the runner enqueues its own validated documents (after the event
  was stored) is not latched; the next poll commits the event and the documents are
  lost permanently.

Only tests are added; no source, lane test, contract or other lane is modified.
"""

from __future__ import annotations

import copy

import pytest
from stats import (
    STANDING_TEAM_METRICS,
    StatsRunner,
    StatsRunnerError,
    ThresholdConfig,
    run_local,
)
from support import VALID, load_json

from generator.simulation import generate_match
from receipts_common.bus import LocalEventBus
from receipts_common.io import ValidatingWriter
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


def is_standing_team_snapshot(document: dict) -> bool:
    entities = document.get("entities")
    if not isinstance(entities, list) or len(entities) != 2:
        return False
    return all(
        entity.get("subject", {}).get("entity_type") == "team"
        and set(entity.get("metrics", {})) == set(STANDING_TEAM_METRICS)
        for entity in entities
    )


def is_whole_match_state_snapshot(document: dict) -> bool:
    """The three-subject request built by ``build_match_state``."""
    entities = document.get("entities")
    if not isinstance(entities, list) or len(entities) != 3:
        return False
    kinds = sorted(entity.get("subject", {}).get("entity_type") for entity in entities)
    return kinds == ["match", "team", "team"]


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


def player(player_id: str, *, x: float = 10.0, y: float = 10.0, speed_kmh: float = 0.0) -> dict:
    return {"player_id": player_id, "x": x, "y": y, "speed_kmh": speed_kmh}


def short_generator_stream(seed: int, limit_ms: int = 20_000) -> list[dict]:
    return [
        event
        for event in generate_match(seed, minutes=2, tracking_hz=1)
        if event["match_time_ms"] <= limit_ms
    ]


# ------------------------------------------------ G1: restored snapshot id identity
def test_a_restarted_service_returns_the_stored_id_for_an_identical_match_state_request(
    fixture_events,
):
    """Requirement 1.4 survives a restart even when a requested metric is undefined.

    The match-state request asks for ``ppda`` for both teams; ``stats_ref`` reports it
    undefined for one team, so the stored document lists six metrics for that team and
    seven for the other. ``SnapshotCache.seed`` keys the document by the six/seven
    emitted metrics, while the builder's request key is seven/seven, so the cache
    misses and allocates a second id for the same request.
    """
    bus = LocalEventBus()
    store = load_store()
    publish_events(bus, fixture_events)
    run_local(
        fixture_events,
        bus=bus,
        store=store,
        group="stats-r2-id-stability",
    )
    stored_state = store.list_documents("matchstate")[0]
    stored_snapshot = next(
        snapshot
        for snapshot in store.list_documents("snapshots")
        if snapshot["snapshot_id"] == stored_state["snapshot_id"]
    )
    assert is_whole_match_state_snapshot(stored_snapshot)

    restarted = StatsRunner(bus, store, group="stats-r2-id-stability-restart")
    rebuilt = restarted.service.match_state(restarted.service.match_id, 16)
    assert rebuilt["snapshot_id"] == stored_state["snapshot_id"], (
        "an identical request returned a new snapshot id after restart; the restored "
        "document was keyed by its emitted metrics, not the requested metric set"
    )


def test_a_crash_before_the_state_store_does_not_duplicate_the_whole_match_snapshot(
    fixture_events,
):
    """A missing match state must be rebuilt from the snapshot the first run stored.

    The first run stores the whole-match snapshot, then fails to append the state. The
    restart must cite the stored snapshot. Today it allocates a second id for the same
    request; the next restart then cannot seed the cache (two documents with one
    canonical request) and the store is unstartable.
    """
    bus = LocalEventBus()
    inner = load_store()
    store = FailingStore(inner, lambda kind, document: kind == "matchstate")
    publish_events(bus, fixture_events)

    first = StatsRunner(bus, store, group="stats-r2-state-crash")
    with pytest.raises(RuntimeError, match="injected store failure"):
        first.run_until_idle(timeout=0)
    assert inner.list_documents("matchstate") == []
    stored_whole = [
        snapshot
        for snapshot in inner.list_documents("snapshots")
        if snapshot["as_of_seq"] == 16 and is_whole_match_state_snapshot(snapshot)
    ]
    assert len(stored_whole) == 1
    original_id = stored_whole[0]["snapshot_id"]

    store.fail = None
    restarted = StatsRunner(bus, inner, group="stats-r2-state-crash")
    restarted.run_until_idle(timeout=0)
    states = inner.list_documents("matchstate")
    assert [state["as_of_seq"] for state in states] == [16]
    assert states[0]["snapshot_id"] == original_id, (
        "the rebuilt state cites a new snapshot id instead of the stored whole-match "
        "snapshot for the same request"
    )
    whole_after = [
        snapshot
        for snapshot in inner.list_documents("snapshots")
        if snapshot["as_of_seq"] == 16 and is_whole_match_state_snapshot(snapshot)
    ]
    assert len(whole_after) == 1, (
        "recovery stored a second whole-match snapshot for one request: "
        f"{[snapshot['snapshot_id'] for snapshot in whole_after]}"
    )

    # A second restart must still be able to seed the cache.
    third = StatsRunner(bus, inner, group="stats-r2-state-crash-restart")
    third.flush()


# ------------------------------------------ G2: reconcile must filter by this match
def test_reconcile_republishes_this_matches_snapshots_when_another_match_has_the_same_ids():
    """Snapshot ids are per match; the bus reconciliation must not compare across matches.

    Match A's store is built on a private bus. Match B then publishes on the shared bus
    and its snapshot ids (1, 2, ...) collide with A's. When A is restarted on the shared
    bus, ``_reconcile_bus`` treats B's records as proof that A's documents were already
    published and leaves A's first snapshots off the bus.
    """
    first_events = short_generator_stream(101, limit_ms=10_000)
    second_events = short_generator_stream(202, limit_ms=10_000)
    first_match = first_events[0]["match_id"]
    second_match = second_events[0]["match_id"]

    private_bus = LocalEventBus()
    first_store = MemoryStore()
    run_local(first_events, bus=private_bus, store=first_store, group="stats-r2-a-private")
    first_ids = [doc["snapshot_id"] for doc in first_store.list_documents("snapshots")]
    assert len(first_ids) >= 2

    shared_bus = LocalEventBus()
    second_store = MemoryStore()
    run_local(second_events, bus=shared_bus, store=second_store, group="stats-r2-b-shared")
    assert set(first_ids) & {
        doc["snapshot_id"] for doc in second_store.list_documents("snapshots")
    }, "the two matches are expected to reuse the same per-match id sequence"

    publish_events(shared_bus, first_events)
    runner = StatsRunner(
        shared_bus, first_store, group="stats-r2-a-shared", match_id=first_match
    )
    runner.flush()

    on_bus = {
        record.doc["snapshot_id"]
        for record in shared_bus.records("snapshots")
        if record.doc.get("match_id") == first_match
        and record.doc.get("type") != "threshold"
    }
    missing = [snapshot_id for snapshot_id in first_ids if snapshot_id not in on_bus]
    assert missing == [], (
        "stored snapshots for this match were not republished because another match "
        f"published the same ids: {missing}"
    )
    assert second_match != first_match


# ------------------------------------- G3: per-match consumer group on a shared bus
def test_a_restarted_runner_does_not_skip_events_when_another_match_shares_the_group():
    """The runner's default group is shared; two matches must not share a committed offset.

    Both runners use the same consumer group (the documented multi-match setup only
    says "multiple runner instances"). B drains the topic and commits the final offset;
    A, which had processed only its first event, restarts after that offset and never
    sees the rest of its own events.
    """
    first_events = short_generator_stream(101)
    second_events = short_generator_stream(202)
    first_match = first_events[0]["match_id"]
    second_match = second_events[0]["match_id"]

    bus = LocalEventBus()
    writer = ValidatingWriter()
    for first, second in zip(first_events, second_events, strict=False):
        writer.publish(bus, "events", first["match_id"], first)
        writer.publish(bus, "events", second["match_id"], second)
    for event in first_events[len(second_events) :]:
        writer.publish(bus, "events", event["match_id"], event)
    for event in second_events[len(first_events) :]:
        writer.publish(bus, "events", event["match_id"], event)

    first_store = MemoryStore()
    second_store = MemoryStore()
    first = StatsRunner(bus, first_store, group="stats-r2-shared-group", match_id=first_match)
    second = StatsRunner(
        bus, second_store, group="stats-r2-shared-group", match_id=second_match
    )
    assert first.run_once(timeout=0) is True
    assert first.last_processed_seq == 1
    second.run_until_idle(timeout=0)
    assert second.last_processed_seq == len(second_events)

    restarted = StatsRunner(
        bus, first_store, group="stats-r2-shared-group", match_id=first_match
    )
    restarted.run_until_idle(timeout=0)
    assert restarted.last_processed_seq == len(first_events), (
        "the restarted runner resumed after the other match's committed offset and "
        f"lost {len(first_events) - restarted.last_processed_seq} events"
    )


# ------------------------------------- G4: the default runner must run the detector
def test_the_default_runner_publishes_a_threshold_notice_for_a_crossing_frame(
    fixture_events,
):
    """Requirement 2.2 is not opt-in: the default thresholds are 30 km/h and 5 km.

    ``run_local`` enables the detector, but a caller using the documented
    ``StatsRunner`` API with no configuration gets no threshold snapshot and no
    notice for a 35 km/h frame. The task-4 defaults are the engine's configured
    thresholds, so the default integration must apply them.
    """
    events = frame_events(
        fixture_events, [(200, [player("p_205", speed_kmh=35.0)])]
    )
    bus = LocalEventBus()
    store = MemoryStore()
    publish_events(bus, events)
    assert ThresholdConfig().speed_kmh == 30.0

    runner = StatsRunner(bus, store, group="stats-r2-default-thresholds")
    runner.run_until_idle(timeout=0)

    notices = [
        record.doc
        for record in bus.records("snapshots")
        if record.doc.get("type") == "threshold"
    ]
    assert [notice["metric"] for notice in notices] == ["speed_kmh"], (
        "the default runner did not run the configured threshold detector"
    )
    cited = next(
        document
        for document in store.list_documents("snapshots")
        if document["snapshot_id"] == notices[0]["snapshot_id"]
    )
    assert cited["entities"][0]["metrics"]["top_speed_kmh"] == 35.0


# ------------------------------------- G5: a boundary failure must not lose documents
def test_a_failure_while_enqueueing_validated_documents_does_not_commit_the_event(
    fixture_events,
):
    """The enqueue validation is a boundary; a failure there must fail the runner closed.

    The event is already stored when the standing snapshots are enqueued. If one of
    those validated documents is rejected, the exception escapes ``_process_event``'s
    try block, so ``_failed`` is not set. The next poll sees the event as a duplicate,
    stores nothing new and commits the record; the document is gone even after a
    restart because the latest standing snapshot is now later than the lost one.
    """
    bus = LocalEventBus()
    store = MemoryStore()
    publish_events(bus, fixture_events)
    runner = StatsRunner(bus, store, group="stats-r2-enqueue-failure")

    original = runner._enqueue_snapshot

    def flaky(snapshot, *, republish: bool = False):
        if snapshot.get("as_of_seq") == 4 and not republish:
            raise StatsRunnerError("injected enqueue failure")
        return original(snapshot, republish=republish)

    runner._enqueue_snapshot = flaky
    with pytest.raises(StatsRunnerError, match="injected enqueue failure"):
        runner.run_until_idle(timeout=0)
    runner._enqueue_snapshot = original

    try:
        runner.run_until_idle(timeout=0)
    except StatsRunnerError:
        pass  # a latched runner is the correct fail-closed behaviour

    stored_at_4 = [
        snapshot
        for snapshot in store.list_documents("snapshots")
        if snapshot.get("as_of_seq") == 4 and is_standing_team_snapshot(snapshot)
    ]
    assert stored_at_4, (
        "the runner committed the event without the standing snapshot it had already "
        "built; the document is lost even though the event is committed"
    )
    assert runner.last_processed_seq == len(fixture_events) or runner._failed is not None


# ------------------------------------- G6: a recovered state must follow its snapshot
class RecordingBus:
    """Wrap a bus and keep the cross-topic publication order."""

    def __init__(self, inner: LocalEventBus) -> None:
        self.inner = inner
        self.published: list[tuple[str, str, dict]] = []

    def publish(self, topic: str, key: str, doc: dict):
        self.published.append((topic, key, copy.deepcopy(doc)))
        return self.inner.publish(topic, key, doc)

    def subscribe(self, topic: str, group: str, from_offset: int = 0):
        return self.inner.subscribe(topic, group, from_offset=from_offset)

    def records(self, topic: str):
        return self.inner.records(topic)


class FailFirstWholeMatchPublish(RecordingBus):
    """Fail the first whole-match snapshot publish once."""

    def __init__(self, inner: LocalEventBus) -> None:
        super().__init__(inner)
        self.failed = False

    def publish(self, topic: str, key: str, doc: dict):
        if (
            topic == "snapshots"
            and not self.failed
            and isinstance(doc.get("entities"), list)
            and len(doc["entities"]) == 3
        ):
            self.failed = True
            self.published.append((topic, key, copy.deepcopy(doc)))
            raise RuntimeError("injected whole-match publish failure")
        return super().publish(topic, key, doc)


def test_a_recovered_match_state_is_published_after_its_whole_match_snapshot():
    """The state must not reach the bus before the snapshot it cites.

    A publish failure leaves the whole-match snapshot stored but absent from the bus
    and the state unstored. On restart ``_recover_match_states`` queues the state,
    then ``_reconcile_bus`` queues the missing snapshot after it, so the state is
    published first.
    """
    events = generate_match(101, minutes=2, tracking_hz=1)
    store = MemoryStore()
    first_bus = FailFirstWholeMatchPublish(LocalEventBus())
    publish_events(first_bus, events)

    first = StatsRunner(first_bus, store, group="stats-r2-state-order")
    with pytest.raises(RuntimeError, match="injected whole-match publish failure"):
        first.run_until_idle(timeout=0)
    assert store.list_documents("matchstate") == []
    stored_whole = [
        snapshot
        for snapshot in store.list_documents("snapshots")
        if isinstance(snapshot.get("entities"), list) and len(snapshot["entities"]) == 3
    ]
    assert len(stored_whole) == 1

    second_bus = RecordingBus(LocalEventBus())
    restarted = StatsRunner(second_bus, store, group="stats-r2-state-order-restart")
    restarted.flush()

    state = next(
        document
        for topic, _, document in second_bus.published
        if topic == "matchstate"
    )
    snapshot_index = next(
        index
        for index, (topic, _, document) in enumerate(second_bus.published)
        if topic == "snapshots" and document.get("snapshot_id") == state["snapshot_id"]
    )
    state_index = next(
        index
        for index, (topic, _, document) in enumerate(second_bus.published)
        if topic == "matchstate" and document["as_of_seq"] == state["as_of_seq"]
    )
    assert snapshot_index < state_index, (
        "the recovered match state was published before the snapshot it cites: "
        f"snapshot index {snapshot_index}, state index {state_index}"
    )


# ------------------------------- G7: recovery keeps notices beside their snapshots
def test_recovered_threshold_notices_stay_adjacent_to_the_snapshot_they_cite():
    """The notice convention is "immediately after the snapshot"; recovery breaks it.

    ``_reconcile_bus`` queues every missing snapshot, then every missing notice, so a
    notice can be separated from its snapshot by the whole snapshot batch.
    """
    events = [
        event
        for event in generate_match(101, minutes=2, tracking_hz=1)
        if event["match_time_ms"] <= 60_000
    ]
    config = ThresholdConfig(speed_kmh=20.0, distance_km=0.05)
    store = MemoryStore()
    run_local(
        events,
        bus=LocalEventBus(),
        store=store,
        group="stats-r2-notice-order",
        threshold_config=config,
    )
    threshold_snapshots = [
        snapshot
        for snapshot in store.list_documents("snapshots")
        if isinstance(snapshot.get("entities"), list)
        and len(snapshot["entities"]) == 1
        and set(snapshot["entities"][0].get("metrics", {}))
        <= {"top_speed_kmh", "distance_km"}
    ]
    assert len(threshold_snapshots) >= 2

    bus = RecordingBus(LocalEventBus())
    restarted = StatsRunner(
        bus, store, group="stats-r2-notice-order-restart", threshold_config=config
    )
    restarted.flush()

    notices = [
        (index, document)
        for index, (topic, _, document) in enumerate(bus.published)
        if topic == "snapshots" and document.get("type") == "threshold"
    ]
    assert notices
    for index, notice in notices:
        assert index > 0, "a threshold notice was the first record on the topic"
        previous = bus.published[index - 1][2]
        assert previous.get("snapshot_id") == notice["snapshot_id"], (
            "recovered threshold notice was not immediately after the snapshot it "
            f"cites: notice {notice['snapshot_id']} followed "
            f"{previous.get('snapshot_id')!r}"
        )


# ------------------------- G8: a changed threshold must not rewrite history
def test_recovery_does_not_reinterpret_a_stored_threshold_with_a_new_config(
    fixture_events,
):
    """A stored fire was created under the old config; recovery must not relabel it.

    The snapshot does not carry the threshold that fired, so ``_reconcile_bus`` uses
    the current ``ThresholdConfig``. Restarting with a lower threshold publishes a
    notice that claims a threshold the fire never crossed.
    """
    events = frame_events(
        fixture_events, [(200, [player("p_205", speed_kmh=35.0)])]
    )
    store = MemoryStore()
    run_local(
        events,
        bus=LocalEventBus(),
        store=store,
        group="stats-r2-config-change",
        threshold_config=ThresholdConfig(speed_kmh=30.0, distance_km=999.0),
    )

    bus = RecordingBus(LocalEventBus())
    restarted = StatsRunner(
        bus,
        store,
        group="stats-r2-config-change-restart",
        threshold_config=ThresholdConfig(speed_kmh=20.0, distance_km=999.0),
    )
    try:
        restarted.flush()
    except StatsRunnerError:
        # Refusing to reconstruct a fire under a different config is acceptable;
        # silently relabelling it with the new threshold is not.
        return

    notice = next(
        (
            document
            for topic, _, document in bus.published
            if topic == "snapshots" and document.get("type") == "threshold"
        ),
        None,
    )
    assert notice is not None, (
        "the runner neither published the historical notice nor failed closed"
    )
    assert notice["threshold"] == 30.0, (
        "the reconstructed notice used the restarted config instead of the threshold "
        f"that created the stored snapshot: {notice['threshold']}"
    )
