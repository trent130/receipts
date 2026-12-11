"""Measured p95 benchmark for full-match snapshot requests (requirement 5.1).

The naive wrapper around ``stats_ref`` is the implementation; this test measures
whether it meets the 100 ms p95 target on a full 90-minute match. If it ever
fails, requirement 5.2 allows incremental accumulators behind the same interface,
gated by the differential test.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from stats import STANDING_TEAM_METRICS, StatsService

from generator.simulation import generate_match

ROOT = Path(__file__).resolve().parents[3]
TARGET_MS = 100.0
SAMPLES = 100


def _demo_config() -> dict:
    return json.loads((ROOT / "config" / "demo.json").read_text(encoding="utf-8"))


def test_full_match_snapshot_p95_is_under_100ms():
    config = _demo_config()
    events = generate_match(
        config["seed"],
        minutes=config["full_match_minutes"],
        tracking_hz=1,
    )
    service = StatsService(events)
    requests = [
        {
            "subject": {"entity_type": "team", "entity_id": team_id},
            "metrics": list(STANDING_TEAM_METRICS),
        }
        for team_id in service.teams
    ]
    first_positive = next(
        index + 1 for index, event in enumerate(events) if event["match_time_ms"] > 0
    )
    timings: list[float] = []
    snapshot_ids: list[str] = []
    for index in range(SAMPLES):
        seq = first_positive + int(
            (len(events) - first_positive) * index / (SAMPLES - 1)
        )
        match_time = service.match_time_ms(seq)
        window = {"from_ms": max(0, match_time - 300_000), "to_ms": match_time}
        started = time.perf_counter()
        document = service.snapshot(service.match_id, seq, window, requests)
        timings.append((time.perf_counter() - started) * 1000)
        snapshot_ids.append(document["snapshot_id"])
    # Every sample must be a distinct request: a repeated (cached) one would
    # make the p95 meaningless.
    assert len(set(snapshot_ids)) == SAMPLES
    timings.sort()
    p95 = timings[94]
    print(
        f"\n{len(events)} events, {SAMPLES} snapshot requests: "
        f"p50 {timings[49]:.2f} ms, p95 {p95:.2f} ms, max {timings[-1]:.2f} ms"
    )
    assert p95 < TARGET_MS, f"snapshot p95 was {p95:.2f} ms, target is {TARGET_MS} ms"
