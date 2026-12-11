from __future__ import annotations

from overlay.compile import FixedClock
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
    assert runner.metrics_response("/nope")[0] == 404
