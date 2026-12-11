"""Re-review (round 2) checks for the fixes in d5a6560."""

from __future__ import annotations

import copy

import validate
from overlay.compile import FixedClock, compile_overlays
from overlay.runner import OverlayRunner

from receipts_common.bus import LocalEventBus
from receipts_common.store import MemoryStore

STAGES = {"interpret": 1, "explain": 0, "verify": 0, "render": 1}


def test_speed_notice_as_of_that_is_not_a_frame_is_still_compiled(fixture_docs):
    """F1: when the snapshot's as_of event is not a frame, the tag must survive."""
    snapshots = copy.deepcopy(fixture_docs["snapshots"])
    snapshot = next(s for s in snapshots if s["snapshot_id"] == "snap_0000002")
    snapshot["as_of_seq"] = 12
    snapshot["window"] = {"from_ms": 0, "to_ms": fixture_docs["events"][11]["match_time_ms"]}

    result = compile_overlays(
        events=fixture_docs["events"],
        claims=fixture_docs["claims"],
        verdicts=fixture_docs["verdicts"],
        snapshots=snapshots,
        profiles=[fixture_docs["profiles"][0]],
        clock=FixedClock("2026-10-14T11:00:00.000Z"),
        stage_timings=dict(STAGES),
    )

    tags = [
        o for o in result.overlays
        if o["kind"] == "player_tag" and o["payload"]["player_id"] == "p_205"
        and o["payload"]["indicator"]
    ]
    assert tags
    assert all(o["timing"]["trigger_seq"] >= 12 for o in tags)


def test_f2_accumulated_runner_output_stays_contract_valid(fixture_docs):
    """F2: an incremental recompile must not leave a stale resolved timeline behind.

    Batch 1 emits a scheduled lower third. Batch 2 adds a higher-priority claim at
    seq 12, which preempts that lower third in the full-stream recompile. The
    victim's record is not republished (its content key is unchanged), so the
    store keeps "scheduled" for it while the displacer is also stored: the
    accumulated stream exceeds the lower-third capacity.
    """
    events = fixture_docs["events"]
    bus, store = LocalEventBus(), MemoryStore()
    for profile in fixture_docs["profiles"]:
        store.append("profiles", profile)
    for event in events[:8]:
        bus.publish("events", event["match_id"], event)
    early = [
        c for c in fixture_docs["claims"]
        if c["claim_id"] in {"cl_0000002", "cl_0000003", "cl_0000005"}
    ]
    early_ids = {c["claim_id"] for c in early}
    for claim in early:
        bus.publish("claims", claim["match_id"], claim)
    for verdict in fixture_docs["verdicts"]:
        if verdict["claim_id"] in early_ids:
            bus.publish("verdicts", verdict["match_id"], verdict)
    runner = OverlayRunner(bus=bus, store=store, clock=FixedClock("2026-10-14T11:00:00.000Z"))
    assert runner.run_until_idle() is not None

    extra = copy.deepcopy(next(c for c in fixture_docs["claims"] if c["claim_id"] == "cl_0000002"))
    extra["claim_id"] = "cl_0000099"
    extra["as_of_seq"] = 12
    extra["salience"] = 0.9
    extra_verdict = copy.deepcopy(
        next(v for v in fixture_docs["verdicts"] if v["verdict_id"] == "vd_0000003")
    )
    extra_verdict["claim_id"] = "cl_0000099"
    extra_verdict["verdict_id"] = "vd_0000099"
    for event in events[8:12]:
        bus.publish("events", event["match_id"], event)
    bus.publish("claims", extra["match_id"], extra)
    bus.publish("verdicts", extra_verdict["match_id"], extra_verdict)
    assert runner.run_until_idle() is not None

    stored = store.list_documents("overlays")
    errors = validate.check_overlays(
        stored,
        fixture_docs["claims"] + [extra],
        events,
        fixture_docs["verdicts"] + [extra_verdict],
        snapshots=[],
        profiles=fixture_docs["profiles"],
    )
    assert errors == []


def test_f2_superseded_overlay_is_not_left_shown(fixture_docs):
    """F2: a rewrite arriving later must not leave the superseded claim's overlay shown."""
    events = fixture_docs["events"]
    bus, store = LocalEventBus(), MemoryStore()
    for profile in fixture_docs["profiles"]:
        store.append("profiles", profile)
    for event in events[:8]:
        bus.publish("events", event["match_id"], event)
    claim = next(c for c in fixture_docs["claims"] if c["claim_id"] == "cl_0000005")
    verdict = next(v for v in fixture_docs["verdicts"] if v["claim_id"] == "cl_0000005")
    bus.publish("claims", claim["match_id"], claim)
    bus.publish("verdicts", verdict["match_id"], verdict)
    runner = OverlayRunner(bus=bus, store=store, clock=FixedClock("2026-10-14T11:00:00.000Z"))
    assert runner.run_until_idle() is not None

    rewrite = copy.deepcopy(claim)
    rewrite["claim_id"] = "cl_0000006"
    rewrite["supersedes"] = "cl_0000005"
    rewrite_verdict = copy.deepcopy(verdict)
    rewrite_verdict["claim_id"] = "cl_0000006"
    rewrite_verdict["verdict_id"] = "vd_0000006"
    rewrite_verdict["attempt"] = 1
    bus.publish("claims", rewrite["match_id"], rewrite)
    bus.publish("verdicts", rewrite_verdict["match_id"], rewrite_verdict)
    assert runner.run_until_idle() is not None

    stored = store.list_documents("overlays")
    errors = validate.check_overlays(
        stored,
        fixture_docs["claims"] + [rewrite],
        events,
        fixture_docs["verdicts"] + [rewrite_verdict],
        snapshots=[],
        profiles=fixture_docs["profiles"],
    )
    assert errors == []
