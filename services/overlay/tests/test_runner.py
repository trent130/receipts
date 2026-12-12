from __future__ import annotations

import copy

import validate
from overlay.compile import FixedClock
from overlay.config import OverlayConfig
from overlay.runner import OverlayRunner

from receipts_common.bus import LocalEventBus
from receipts_common.store import MemoryStore


def test_runner_drains_validating_subscriptions_publishes_and_stores(fixture_docs):
    bus = LocalEventBus()
    store = MemoryStore()
    for event in fixture_docs["events"]:
        bus.publish("events", event["match_id"], event)
    for claim in fixture_docs["claims"]:
        bus.publish("claims", claim["match_id"], claim)
    for verdict in fixture_docs["verdicts"]:
        bus.publish("verdicts", verdict["match_id"], verdict)
    for snapshot in fixture_docs["snapshots"]:
        bus.publish("snapshots", snapshot["match_id"], snapshot)
    for profile in fixture_docs["profiles"]:
        store.append("profiles", profile)

    runner = OverlayRunner(
        bus=bus,
        store=store,
        clock=FixedClock("2026-10-14T10:00:00.000Z"),
    )
    result = runner.run_until_idle(timeout=0.001)

    assert result is not None
    assert result.overlays
    assert len(bus.records("overlays")) == len(result.overlays)
    assert store.list_documents("overlays") == result.overlays
    assert result.metrics.unverified_shown == 0


def test_runner_exposes_a_scrapeable_metrics_endpoint(fixture_docs):
    bus = LocalEventBus()
    store = MemoryStore()
    for topic, docs in (
        ("events", fixture_docs["events"]),
        ("claims", fixture_docs["claims"]),
        ("verdicts", fixture_docs["verdicts"]),
        ("snapshots", fixture_docs["snapshots"]),
    ):
        for doc in docs:
            bus.publish(topic, doc["match_id"], doc)
    for profile in fixture_docs["profiles"]:
        store.append("profiles", profile)
    runner = OverlayRunner(bus=bus, store=store, clock=FixedClock("2026-10-14T11:00:00.000Z"))
    runner.run_until_idle()

    status, headers, body = runner.metrics_response()
    assert status == 200
    assert headers["Content-Type"].startswith("text/plain")
    assert "overlay_latency_ms" in body
    assert "overlay_density_omitted_total" in body
    assert "overlay_shown_unverified_claims_total 0" in body
    assert runner.metrics_response("/nope")[0] == 404


def _feed(bus, store, fixture_docs):
    for topic, docs in (
        ("events", fixture_docs["events"]),
        ("claims", fixture_docs["claims"]),
        ("verdicts", fixture_docs["verdicts"]),
        ("snapshots", fixture_docs["snapshots"]),
    ):
        for doc in docs:
            bus.publish(topic, doc["match_id"], doc)
    for profile in fixture_docs["profiles"]:
        store.append("profiles", profile)


def test_runner_uses_consumer_offsets_and_is_idempotent(fixture_docs):
    bus = LocalEventBus()
    store = MemoryStore()
    _feed(bus, store, fixture_docs)
    runner = OverlayRunner(bus=bus, store=store, clock=FixedClock("2026-10-14T11:00:00.000Z"))

    first = runner.run_until_idle()
    published = len(bus.records("overlays"))
    second = runner.run_until_idle()

    assert first is not None
    assert second is None
    assert published == len(first.overlays)
    assert len(bus.records("overlays")) == published


def test_runner_dead_letters_invalid_documents(fixture_docs):
    bus = LocalEventBus()
    store = MemoryStore()
    _feed(bus, store, fixture_docs)
    invalid = copy.deepcopy(fixture_docs["events"][0])
    invalid["event_id"] = "ev_9999999"
    invalid["seq"] = len(fixture_docs["events"]) + 1
    del invalid["type"]
    bus.publish("events", invalid["match_id"], invalid)
    runner = OverlayRunner(bus=bus, store=store, clock=FixedClock("2026-10-14T11:00:00.000Z"))

    result = runner.run_until_idle()

    assert result is not None
    assert runner.dead_letters
    assert runner.dead_letters[0].topic == "events"


def threshold_notice(snapshot_id: str = "snap_0000002") -> dict:
    """The exact notice shape the stats runner publishes for a speed fire."""
    return {
        "type": "threshold",
        "match_id": "ngt-ald-demo01",
        "seq": 10,
        "match_time_ms": 8000,
        "player_id": "p_205",
        "metric": "speed_kmh",
        "snapshot_metric": "top_speed_kmh",
        "threshold": 10.0,
        "observed": 12.4,
        "snapshot_id": snapshot_id,
    }


def test_runner_passes_threshold_notices_to_the_compiler(fixture_docs):
    bus = LocalEventBus()
    store = MemoryStore()
    _feed(bus, store, fixture_docs)
    bus.publish("notices", fixture_docs["events"][0]["match_id"], threshold_notice())
    runner = OverlayRunner(
        bus=bus,
        store=store,
        clock=FixedClock("2026-10-14T11:00:00.000Z"),
        config=OverlayConfig(derive_threshold_notices=False),
    )

    result = runner.run_until_idle()
    tags = [
        overlay
        for overlay in result.overlays
        if overlay["kind"] == "player_tag" and overlay["payload"]["indicator"]
    ]

    assert tags
    assert all(tag["payload"]["indicator"]["observed"] == 12.4 for tag in tags)


def test_runner_does_not_read_notices_from_the_snapshots_topic(fixture_docs):
    bus = LocalEventBus()
    store = MemoryStore()
    _feed(bus, store, fixture_docs)
    # A notice is not a snapshot: publishing it on the snapshots topic must be
    # dead-lettered by the validating reader, never silently accepted.
    bus.publish("snapshots", fixture_docs["events"][0]["match_id"], threshold_notice())
    runner = OverlayRunner(
        bus=bus,
        store=store,
        clock=FixedClock("2026-10-14T11:00:00.000Z"),
        config=OverlayConfig(derive_threshold_notices=False),
    )

    runner.run_until_idle()

    assert runner.dead_letters
    assert runner.dead_letters[0].topic == "snapshots"
    assert runner._notices == []


def test_runner_dead_letters_a_malformed_notice(fixture_docs):
    bus = LocalEventBus()
    store = MemoryStore()
    _feed(bus, store, fixture_docs)
    bus.publish("notices", fixture_docs["events"][0]["match_id"], {"type": "threshold"})
    runner = OverlayRunner(
        bus=bus,
        store=store,
        clock=FixedClock("2026-10-14T11:00:00.000Z"),
        config=OverlayConfig(derive_threshold_notices=False),
    )

    runner.run_until_idle()

    assert [record.topic for record in runner.dead_letters] == ["notices"]
    assert runner._notices == []


def test_runner_output_is_deterministic_with_a_fixed_clock(fixture_docs):
    def run():
        bus = LocalEventBus()
        store = MemoryStore()
        _feed(bus, store, fixture_docs)
        runner = OverlayRunner(
            bus=bus, store=store, clock=FixedClock("2026-10-14T11:00:00.000Z")
        )
        return runner.run_until_idle().overlays

    def strip_latency(overlays):
        return [
            {key: value for key, value in item.items() if key != "latency"} for item in overlays
        ]

    assert strip_latency(run()) == strip_latency(run())


def test_runner_handles_a_second_batch_without_reusing_ids(fixture_docs):
    bus, store = LocalEventBus(), MemoryStore()
    for profile in fixture_docs["profiles"]:
        store.append("profiles", profile)
    for event in fixture_docs["events"][:8]:
        bus.publish("events", event["match_id"], event)
    early_claims = [
        claim
        for claim in fixture_docs["claims"]
        if claim["claim_id"] in {"cl_0000002", "cl_0000003", "cl_0000005"}
    ]
    early_claims_by_id = {claim["claim_id"] for claim in early_claims}
    for claim in early_claims:
        bus.publish("claims", claim["match_id"], claim)
    for verdict in fixture_docs["verdicts"]:
        if verdict["claim_id"] in early_claims_by_id:
            bus.publish("verdicts", verdict["match_id"], verdict)
    runner = OverlayRunner(bus=bus, store=store, clock=FixedClock("2026-10-14T11:00:00.000Z"))

    first = runner.run_until_idle()
    assert first is not None
    assert first.overlays
    # Nothing can be final while the first lower third is still running.
    assert store.list_documents("overlays") == []

    for claim in fixture_docs["claims"]:
        if claim["claim_id"] not in early_claims_by_id:
            bus.publish("claims", claim["match_id"], claim)
    for verdict in fixture_docs["verdicts"]:
        if verdict["claim_id"] not in early_claims_by_id:
            bus.publish("verdicts", verdict["match_id"], verdict)
    for snapshot in fixture_docs["snapshots"]:
        bus.publish("snapshots", snapshot["match_id"], snapshot)
    for event in fixture_docs["events"][8:]:
        bus.publish("events", event["match_id"], event)

    second = runner.run_until_idle()

    assert second is not None
    assert any(overlay["kind"] == "stat_card" for overlay in second.overlays)
    stored = store.list_documents("overlays")
    stored_ids = [overlay["overlay_id"] for overlay in stored]
    assert len(stored_ids) == len(set(stored_ids))
    # The whole match is drained, so every decision is final and the accumulated
    # audit stream is a valid resolved timeline with actual shown overlays.
    assert validate.check_overlays(
        stored,
        fixture_docs["claims"],
        fixture_docs["events"],
        fixture_docs["verdicts"],
        snapshots=fixture_docs["snapshots"],
        profiles=fixture_docs["profiles"],
    ) == []
    assert [overlay for overlay in stored if overlay["disposition"] in {"scheduled", "preempted"}]


def test_runner_shows_overlays_in_replay_mode(fixture_docs):
    bus, store = LocalEventBus(), MemoryStore()
    _feed(bus, store, fixture_docs)
    runner = OverlayRunner(bus=bus, store=store, clock=FixedClock("2026-10-14T11:00:00.000Z"))

    result = runner.run_until_idle()

    assert result is not None
    shown = [
        overlay
        for overlay in result.overlays
        if overlay["disposition"] in {"scheduled", "preempted"}
    ]
    assert shown


def test_runner_live_mode_drops_overlays_that_missed_their_window(fixture_docs):
    bus, store = LocalEventBus(), MemoryStore()
    _feed(bus, store, fixture_docs)
    runner = OverlayRunner(
        bus=bus,
        store=store,
        clock=FixedClock("2026-10-14T11:00:00.000Z"),
        live=True,
    )

    result = runner.run_until_idle()

    assert result is not None
    assert all(overlay["disposition"] == "dropped" for overlay in result.overlays)
    assert any(overlay["drop_reason"] == "stale" for overlay in result.overlays)
