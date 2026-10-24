"""Review tests for task 4, round 3: the round-2 gap replay and 4 dp trigger.

Round 2 added a running distance sum that replays tracking frames the service already
holds when the detector is advanced across a seq gap. Two error paths are not covered
by the lane or earlier review tests:

* retrying a live frame after a gap replays the same intermediate frames again. The
  backwards replay is treated as a linked step because the time difference is
  negative, so the running distance is double-counted. It is only a trigger, but it
  no longer mirrors the published distance and can put the detector back into the
  per-frame ``recompute`` path the round-1 fix removed.
* the fire loop only looks at players in the live frame's payload. A player who
  crosses the distance threshold in a replayed intermediate frame and then leaves
  the tracking stream (a substitution) is never fired: the crossing is silently
  lost even though ``stats_ref`` still publishes the over-threshold distance.

The last test pins the exact ``stats_ref.ROUND_DP`` value. The lane's rounding test
passes a mutation from 4 dp to 3 dp, so the 4 dp requirement is not pinned by the
current suite.
"""

from __future__ import annotations

import copy

import pytest
import validate as contracts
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


def _distance(service: StatsService, player_id: str, seq: int, match_time_ms: int):
    return service.recompute(
        {"entity_type": "player", "entity_id": player_id},
        "distance_km",
        {"from_ms": 0, "to_ms": match_time_ms},
        seq,
        match_id=service.match_id,
    )["value"]


def test_a_retry_after_a_gap_does_not_double_count_the_running_distance(
    fixture_events,
):
    """A failed live frame must not make the retry replay the gap twice.

    The detector first sees the old frame seq 4, then the live frame seq 8. The gap
    replay updates the running distance through seq 8, then the distance ``recompute``
    fails. On retry, ``_last_seq`` is still 4, so the same frames 5..7 are replayed
    while ``_last_position`` already points at seq 8. The backwards steps have a
    negative time delta, pass the ``<= max_gap_ms`` link test, and add their chords
    again. The running sum is 100 m while ``stats_ref`` publishes 0.04 km.
    """
    frames = [
        _frame(
            fixture_events,
            4 + index,
            200 + 200 * index,
            [_player("p_205", x=10.0 + 10.0 * index)],
        )
        for index in range(5)
    ]
    service = StatsService(fixture_events[:3])
    for frame in frames:
        service.add_event(frame, validated=True)
    detector = ThresholdDetector(
        service, ThresholdConfig(speed_kmh=999.0, distance_km=0.02)
    )

    assert detector.on_frame(frames[0]) == []

    original = service.recompute
    calls = 0

    def flaky(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise StatsRequestError("transient failure")
        return original(*args, **kwargs)

    service.recompute = flaky
    with pytest.raises(StatsRequestError, match="transient"):
        detector.on_frame(frames[-1])
    assert detector.last_fire_ms("p_205", "distance_km") is None

    service.recompute = original
    fires = detector.on_frame(frames[-1])
    assert [
        (fire.notice["match_time_ms"], fire.notice["observed"]) for fire in fires
    ] == [(1000, 0.04)]

    published = _distance(service, "p_205", frames[-1]["seq"], 1000)
    assert published == 0.04
    assert detector._distance_m["p_205"] / 1000.0 == pytest.approx(
        published, abs=1e-9
    ), (
        "the retry replayed the gap a second time; the running estimate is no longer "
        "the published distance, so the trigger can ask recompute on frames that "
        "cannot cross and the round-1 quadratic path returns"
    )
    assert detector.on_frame(frames[-1]) == []


def test_a_failure_during_gap_replay_does_not_double_count_on_retry(fixture_events):
    """A failure part-way through the gap replay must not corrupt the retry.

    The replay raises after seq 6 has been incorporated. The retry starts at seq 5
    again and replays seq 5 and seq 6 backwards before continuing, adding the same
    steps a second time.
    """
    frames = [
        _frame(
            fixture_events,
            4 + index,
            200 + 200 * index,
            [_player("p_205", x=10.0 + 10.0 * index)],
        )
        for index in range(5)
    ]
    service = StatsService(fixture_events[:3])
    for frame in frames:
        service.add_event(frame, validated=True)
    detector = ThresholdDetector(
        service, ThresholdConfig(speed_kmh=999.0, distance_km=0.02)
    )
    assert detector.on_frame(frames[0]) == []

    original = detector._update_distance
    calls = 0

    def flaky(event):
        nonlocal calls
        calls += 1
        if calls == 3:  # seq 5 and seq 6 are in, seq 7 fails
            raise RuntimeError("transient failure")
        return original(event)

    detector._update_distance = flaky
    with pytest.raises(RuntimeError, match="transient"):
        detector.on_frame(frames[-1])
    detector._update_distance = original

    fires = detector.on_frame(frames[-1])
    assert [
        (fire.notice["match_time_ms"], fire.notice["observed"]) for fire in fires
    ] == [(1000, 0.04)]
    published = _distance(service, "p_205", frames[-1]["seq"], 1000)
    assert detector._distance_m["p_205"] / 1000.0 == pytest.approx(
        published, abs=1e-9
    ), "the retry replayed the partially processed gap and double-counted distance"


def test_a_gap_crossing_is_not_lost_when_the_player_leaves_before_the_live_frame(
    fixture_events,
):
    """A player who crosses in a replayed frame and is then substituted off must fire.

    The detector first sees seq 4, then the live frame seq 10. p_205 moves 10 m per
    frame and crosses the 0.05 km threshold at seq 9; it is absent from the live
    frame (substituted off). The fire loop only iterates the live payload, so no
    notice is produced even though the whole-match distance at seq 10 is 0.05 km.
    The player never reappears, so the notice is lost for the rest of the match.
    """
    frames = []
    for index in range(7):
        players = [_player("p_207", x=10.0)]
        if index < 6:
            players.insert(0, _player("p_205", x=10.0 + 10.0 * index))
        frames.append(
            _frame(fixture_events, 4 + index, 200 + 200 * index, players)
        )
    service = StatsService(fixture_events[:3])
    for frame in frames:
        service.add_event(frame, validated=True)
    detector = ThresholdDetector(
        service, ThresholdConfig(speed_kmh=999.0, distance_km=0.05)
    )

    assert detector.on_frame(frames[0]) == []
    fires = detector.on_frame(frames[-1])

    published = _distance(service, "p_205", frames[-1]["seq"], 1400)
    assert published == 0.05
    assert [fire.notice["player_id"] for fire in fires] == ["p_205"], (
        "p_205 crossed 0.05 km in the replayed frame seq 9 but is absent from the "
        "live frame seq 10; the live-payload fire loop drops the notice"
    )
    assert fires[0].notice["observed"] == 0.05
    assert fires[0].snapshot["entities"][0]["metrics"]["distance_km"] == 0.05
    assert contracts.validate_snapshot(fires[0].snapshot) == []
    assert contracts.check_snapshots([fires[0].snapshot], service.events) == []


@pytest.mark.parametrize(
    ("distance_m", "threshold", "fires"),
    [
        # 19.4 m publishes as 0.0194. A 3 dp trigger would round it to 0.019 and
        # miss the crossing at 0.0192; the 4 dp trigger must fire.
        (19.4, 0.0192, True),
        # Just above the published 4 dp value: no crossing.
        (19.4, 0.0195, False),
        # Half-way at 4 dp: 19.95 m publishes as 0.0199 (the same float rule as
        # stats_ref); it is a crossing at 0.0199 but not at 0.0200.
        (19.95, 0.0199, True),
        (19.95, 0.0200, False),
    ],
)
def test_distance_trigger_pins_the_four_decimal_place_value(
    fixture_events, distance_m, threshold, fires
):
    """The trigger must round exactly like ``stats_ref``: 4 dp, not 3.

    The lane's rounding test uses 19.99 m -> 0.02, which rounds the same at 3 dp
    and 4 dp, so a mutation to ``round(..., 3)`` passes the whole suite. 19.4 m
    publishes as 0.0194; at a 0.0192 threshold the 4 dp trigger fires and a 3 dp
    trigger does not.
    """
    frames = [
        _frame(fixture_events, 4, 200, [_player("p_205", x=10.0)]),
        _frame(fixture_events, 5, 400, [_player("p_205", x=10.0 + distance_m)]),
    ]
    service = StatsService(fixture_events[:3])
    for frame in frames:
        service.add_event(frame, validated=True)
    detector = ThresholdDetector(
        service, ThresholdConfig(speed_kmh=999.0, distance_km=threshold)
    )
    produced = []
    for frame in frames:
        produced.extend(detector.on_frame(frame))

    published = _distance(service, "p_205", 5, 400)
    if fires:
        assert [(fire.notice["match_time_ms"], fire.notice["observed"]) for fire in produced] == [
            (400, published)
        ]
        assert published >= threshold
    else:
        assert produced == []
        assert published is None or published < threshold
