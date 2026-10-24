"""Review tests for task 4, requirements 2.2 and 2.3.

Three behaviours are not covered by the lane suite:

* a failure on a later player in the same tracking frame must not leave an earlier
  player's cooldown armed, otherwise the retry silently drops that player's notice;
* the 60 s cooldown for distance must be per player and must allow exactly 60 s; the
  lane suite pins that boundary only for speed and uses one player for distance;
* distance detection must not recompute whole-match distance for every player on
  every tracking frame. The service's ``StatsContext`` is O(events) and the cache
  only holds one context per ``as_of_seq``, so the current loop is quadratic in the
  frame count. A 60 s / 5 Hz stream is a small, reproducible slice of the runner's
  normal input; the 90-minute match is the acceptance target.
"""

from __future__ import annotations

import copy
import time

import pytest
from stats.service import StatsRequestError, StatsService
from stats.standing import ThresholdConfig, ThresholdDetector


def _player(
    player_id: str,
    *,
    x: float = 10.0,
    y: float = 10.0,
    speed_kmh: float = 0.0,
) -> dict:
    return {"player_id": player_id, "x": x, "y": y, "speed_kmh": speed_kmh}


def _frame(fixture_events, seq: int, match_time_ms: int, players: list[dict]) -> dict:
    frame = copy.deepcopy(fixture_events[9])
    frame.update(seq=seq, event_id=f"ev_{seq:07d}", match_time_ms=match_time_ms)
    frame["payload"] = {
        "frame_index": seq - 4,
        "ball": {"x": 50.0, "y": 34.0, "z": 0.1, "speed_kmh": 0.0},
        "players": players,
    }
    return frame


def test_a_later_player_failure_does_not_lose_an_earlier_notice(fixture_events):
    """A mid-frame failure must not arm the cooldown for a notice not yet returned.

    The first player's snapshot succeeds, then the second player's snapshot fails
    transiently. The caller retries the same frame. Both notices must be returned by
    the retry; the first player's notice was never delivered before the failure, so
    suppressing it because its cooldown was armed is data loss (requirement 2.2 and
    the "cooldown only after a successful emission" rule).
    """
    frame = _frame(
        fixture_events,
        4,
        200,
        [
            _player("p_205", speed_kmh=31.0),
            _player("p_207", speed_kmh=31.0),
        ],
    )
    service = StatsService(fixture_events[:3])
    detector = ThresholdDetector(service)
    service.add_event(frame)

    original = service.snapshot
    calls = 0

    def flaky(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise StatsRequestError("transient failure")
        return original(*args, **kwargs)

    service.snapshot = flaky
    with pytest.raises(StatsRequestError, match="transient"):
        detector.on_frame(frame)
    assert detector.last_fire_ms("p_205", "speed_kmh") is None, (
        "the failed frame returned nothing, so no notice reached the caller; "
        "arming p_205's cooldown loses its notice on retry"
    )

    service.snapshot = original
    fires = detector.on_frame(frame)
    assert [fire.notice["player_id"] for fire in fires] == ["p_205", "p_207"]
    assert [fire.notice["match_time_ms"] for fire in fires] == [200, 200]
    assert detector.last_fire_ms("p_205", "speed_kmh") == 200
    assert detector.last_fire_ms("p_207", "speed_kmh") == 200


def test_distance_cooldown_is_per_player_and_allows_exactly_sixty_seconds(fixture_events):
    """The 60 s cooldown applies to distance too, and it is per player.

    The lane suite pins the exact 60 s boundary only for speed and exercises the
    distance cooldown only with one player. A distance-only cooldown of 120 s, or a
    distance cooldown shared across players, therefore passes the lane suite even
    though it violates requirement 2.3 for the distance threshold.
    """
    frames = []
    for index, match_time_ms in enumerate((200, 400, 600, 60_600), start=4):
        players = [
            _player("p_205", x=10.0 * (index - 3)),
            _player("p_207", x=10.0 * (index - 3)),
        ]
        frames.append(_frame(fixture_events, index, match_time_ms, players))

    service = StatsService(fixture_events[:3])
    detector = ThresholdDetector(service, ThresholdConfig(distance_km=0.02))
    fires = []
    for frame in frames:
        service.add_event(frame, validated=True)
        fires.extend(detector.on_frame(frame))

    assert [
        (fire.notice["player_id"], fire.notice["match_time_ms"])
        for fire in fires
    ] == [
        ("p_205", 600),
        ("p_207", 600),
        ("p_205", 60_600),
        ("p_207", 60_600),
    ]
    assert detector.last_fire_ms("p_205", "distance_km") == 60_600
    assert detector.last_fire_ms("p_207", "distance_km") == 60_600


def test_distance_detection_on_a_realistic_frame_stream_is_not_quadratic(fixture_events):
    """Distance detection must stay usable on the runner's normal 5 Hz stream.

    The stream is 60 s of 5 Hz tracking with all 22 players and no distance fire
    (30 m travelled against the 5 km default). The detector currently calls
    ``StatsService.recompute`` for every player on every frame; each call builds a
    fresh ``StatsContext`` (the LRU holds 8, and every frame has a new ``as_of_seq``)
    and scans every frame. That is quadratic: 301 frames already take ~2 s here, so
    a 90-minute match would take hours before the runner could publish anything.
    The budget is deliberately loose; an incremental distance accumulator (the
    design's task-8 fallback) or a cheap trigger check is far below it.
    """
    player_ids = [p["player_id"] for p in fixture_events[0]["payload"]["players"]]
    frames = []
    for index in range(301):
        seq = 4 + index
        match_time_ms = 200 * (index + 1)
        players = [
            _player(
                player_id,
                x=10.0 + 0.1 * (index % 50),
                y=10.0 + 0.1 * rank,
                speed_kmh=10.0,
            )
            for rank, player_id in enumerate(player_ids)
        ]
        frames.append(_frame(fixture_events, seq, match_time_ms, players))

    service = StatsService(fixture_events[:3])
    detector = ThresholdDetector(service, ThresholdConfig(distance_km=5.0))
    started = time.perf_counter()
    fires = []
    for frame in frames:
        service.add_event(frame, validated=True)
        fires.extend(detector.on_frame(frame))
    elapsed = time.perf_counter() - started

    assert fires == []
    assert elapsed < 0.5, (
        f"60 s of 5 Hz tracking with {len(player_ids)} players took {elapsed:.2f}s; "
        "distance detection recomputes whole-match distance per player per frame, "
        "so a 90-minute match is quadratic and cannot drive the runner"
    )
