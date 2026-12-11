"""Failing tests for the open findings in .agent/REVIEW-lane.md (lane review).

They are expected to fail until the implementer fixes the findings; do not
weaken or delete them without an approved entry in the review file.
"""

from __future__ import annotations

import copy

from overlay.compile import FixedClock, compile_overlays
from overlay.runner import OverlayRunner

from receipts_common.bus import LocalEventBus
from receipts_common.store import MemoryStore

STAGES = {"interpret": 1, "explain": 0, "verify": 0, "render": 1}


def test_f1_speed_notice_trigger_is_never_before_the_cited_snapshot_as_of(fixture_docs):
    """F1: a contract-valid snapshot whose top speed happened before its as_of event.

    snap_0000002 is moved to as_of_seq 11 (window 0..8200 ms, recomputed cleanly by
    contracts.check_snapshots). p_205's top speed 12.4 km/h is at the seq 10 frame, so
    the derived notice triggers at 10 while the cited snapshot says 11.
    """
    snapshots = copy.deepcopy(fixture_docs["snapshots"])
    snapshot = next(s for s in snapshots if s["snapshot_id"] == "snap_0000002")
    snapshot["as_of_seq"] = 11
    snapshot["window"] = {"from_ms": 0, "to_ms": fixture_docs["events"][10]["match_time_ms"]}

    result = compile_overlays(
        events=fixture_docs["events"],
        claims=fixture_docs["claims"],
        verdicts=fixture_docs["verdicts"],
        snapshots=snapshots,
        profiles=[fixture_docs["profiles"][0]],
        clock=FixedClock("2026-10-14T11:00:00.000Z"),
        stage_timings=dict(STAGES),
    )

    for overlay in result.overlays:
        snapshot_id = overlay["source"].get("snapshot_id")
        if snapshot_id:
            cited = next(s for s in snapshots if s["snapshot_id"] == snapshot_id)
            assert cited["as_of_seq"] <= overlay["timing"]["trigger_seq"]


def test_f2_runner_handles_a_second_batch(fixture_docs):
    """F2: claims arriving after the first event batch crash the runner (no state kept)."""
    bus, store = LocalEventBus(), MemoryStore()
    for profile in fixture_docs["profiles"]:
        store.append("profiles", profile)
    for event in fixture_docs["events"][:8]:
        bus.publish("events", event["match_id"], event)
    runner = OverlayRunner(
        bus=bus, store=store, clock=FixedClock("2026-10-14T11:00:00.000Z")
    )
    assert runner.run_until_idle() is not None

    for topic, docs in (
        ("claims", fixture_docs["claims"]),
        ("verdicts", fixture_docs["verdicts"]),
        ("snapshots", fixture_docs["snapshots"]),
    ):
        for doc in docs:
            bus.publish(topic, doc["match_id"], doc)
    for event in fixture_docs["events"][8:]:
        bus.publish("events", event["match_id"], event)

    second = runner.run_until_idle()

    assert second is not None
    assert any(o["kind"] == "stat_card" for o in second.overlays)
