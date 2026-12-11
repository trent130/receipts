"""Review tests for task 4, round 2: the incremental distance trigger.

The round-1 fix replaced the per-frame ``recompute`` with a running distance sum.
The sum is only a trigger; the emitted value still comes from ``stats_ref``. That is
safe only while the trigger is a lower bound for the *published* (4 dp rounded)
distance. These tests pin the cases where the running sum can stop matching the
service: the rounding boundary, a delivery gap after a mid-stream attach, the seed
before the first delivered frame, and the exact frame-link boundary.
"""

from __future__ import annotations

import copy

from stats.service import StatsService
from stats.standing import ThresholdConfig, ThresholdDetector


def _player(
    player_id: str,
    *,
    x: float = 10.0,
    y: float = 10.0,
    speed_kmh: float = 10.0,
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


def _distance(service: StatsService, player_id: str, seq: int, match_time_ms: int):
    return service.recompute(
        {"entity_type": "player", "entity_id": player_id},
        "distance_km",
        {"from_ms": 0, "to_ms": match_time_ms},
        seq,
        match_id=service.match_id,
    )["value"]


def test_distance_trigger_uses_the_rounded_value_that_the_snapshot_publishes(
    fixture_events,
):
    """A distance that publishes as the threshold must fire even if it is below it.

    ``stats_ref`` rounds every metric to 4 dp, so 19.99 m publishes as ``0.02`` km.
    The trigger compares the unrounded running sum (0.01999) with the 0.02 threshold
    and never asks the service; the player then leaves the linked stream, so the
    notice is lost for the rest of the match. The old per-frame ``recompute`` path
    fired here because the authoritative value was ``0.02``. A trigger for a rounded
    metric must compare the rounded value (or a lower bound at least half a rounding
    unit below the threshold).
    """
    frames = [
        _frame(fixture_events, 4, 200, [_player("p_205", x=10.0)]),
        _frame(fixture_events, 5, 400, [_player("p_205", x=19.99)]),
        _frame(fixture_events, 6, 600, [_player("p_205", x=29.99)]),
        # A 400 ms step is not linked by stats_ref's 1.5 x 200 ms rule, so the
        # published distance stays at 0.02 and the crossing frame is the only chance.
        _frame(fixture_events, 7, 1000, [_player("p_205", x=100.0)]),
        _frame(fixture_events, 8, 1200, [_player("p_205", x=100.0)]),
    ]
    service = StatsService(fixture_events[:3])
    detector = ThresholdDetector(
        service, ThresholdConfig(speed_kmh=999.0, distance_km=0.02)
    )
    fires = []
    for frame in frames:
        service.add_event(frame, validated=True)
        assert _distance(service, "p_205", frame["seq"], frame["match_time_ms"]) in (
            None,
            0.01,
            0.02,
        )
        fires.extend(detector.on_frame(frame))

    assert [(fire.notice["match_time_ms"], fire.notice["observed"]) for fire in fires] == [
        (600, 0.02)
    ], (
        "the service publishes distance_km = 0.02 at 600 ms, but the unrounded "
        "running sum 0.01999 km suppresses the trigger and the notice is never sent"
    )


def test_a_distance_crossing_is_not_missed_after_a_delivered_frame_gap(fixture_events):
    """A forward seq gap must not silently drop the frames the service already holds.

    A detector attached at an old replay frame (seq 4) and then advanced to the live
    frame (seq 13) accepts the jump. The running sum only links seq 4 to seq 13, and
    the 1.8 s gap is not linked, so it believes the player has travelled 0 m while
    ``stats_ref`` publishes 0.027 km over the frames the service holds. The old
    per-frame ``recompute`` fired at seq 13. Either fill the intermediate frames from
    ``service.events`` or reject a forward gap instead of undercounting forever.
    """
    frames = []
    for index in range(10):
        frames.append(
            _frame(
                fixture_events,
                4 + index,
                200 + 200 * index,
                [_player("p_205", x=10.0 + 3.0 * index)],
            )
        )
    service = StatsService(fixture_events[:3])
    for frame in frames:
        service.add_event(frame, validated=True)
    detector = ThresholdDetector(
        service, ThresholdConfig(speed_kmh=999.0, distance_km=0.02)
    )

    first = detector.on_frame(frames[0])
    assert first == []
    fires = detector.on_frame(frames[-1])

    published = _distance(
        service, "p_205", frames[-1]["seq"], frames[-1]["match_time_ms"]
    )
    assert published is not None and published >= 0.02
    assert [fire.notice["match_time_ms"] for fire in fires] == [
        frames[-1]["match_time_ms"]
    ], (
        f"stats_ref publishes {published} km at seq {frames[-1]['seq']}, but the "
        "running sum skipped the frames between the replay frame and the live frame"
    )


def test_distance_seed_covers_history_before_the_first_delivered_frame(fixture_events):
    """Attaching mid-stream must count the steps before the first frame delivered.

    The seed is the only thing that makes a mid-stream detector's distance agree
    with the whole-match window. An off-by-one seed (or no seed) still passes the
    existing suite because every lane and review test starts at the first frame.
    """
    frames = [
        _frame(fixture_events, 4, 200, [_player("p_205", x=10.0)]),
        _frame(fixture_events, 5, 400, [_player("p_205", x=28.0)]),
        _frame(fixture_events, 6, 600, [_player("p_205", x=30.0)]),
    ]
    service = StatsService(fixture_events[:3])
    for frame in frames:
        service.add_event(frame, validated=True)
    detector = ThresholdDetector(
        service, ThresholdConfig(speed_kmh=999.0, distance_km=0.02)
    )

    fires = detector.on_frame(frames[2])
    assert [(fire.notice["match_time_ms"], fire.notice["observed"]) for fire in fires] == [
        (600, 0.02)
    ], (
        "the first delivered frame is seq 6; the 18 m step at seq 4-5 and the 2 m "
        "step at seq 5-6 are both before/at it, so the whole-match distance is 0.02"
    )


def test_distance_links_a_step_at_exactly_the_maximum_frame_gap(fixture_events):
    """stats_ref links a step at exactly 1.5 x the frame interval; the sum must too.

    At 5 Hz the limit is 300 ms. A strict comparison drops the crossing step and,
    if the player then leaves the linked stream, loses the notice.
    """
    frames = [
        _frame(fixture_events, 4, 200, [_player("p_205", x=10.0)]),
        _frame(fixture_events, 5, 500, [_player("p_205", x=30.0)]),
        _frame(fixture_events, 6, 900, [_player("p_205", x=100.0)]),
    ]
    service = StatsService(fixture_events[:3])
    detector = ThresholdDetector(
        service, ThresholdConfig(speed_kmh=999.0, distance_km=0.02)
    )
    fires = []
    for frame in frames:
        service.add_event(frame, validated=True)
        fires.extend(detector.on_frame(frame))

    assert [(fire.notice["match_time_ms"], fire.notice["observed"]) for fire in fires] == [
        (500, 0.02)
    ], "a 300 ms step is linked by stats_ref's <= rule and must count in the sum"
