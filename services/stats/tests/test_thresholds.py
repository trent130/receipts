"""Task 4: threshold detector (requirements 2.2 and 2.3).

The detector watches tracking frames, asks the service for a minimal one-player
snapshot and emits a ``threshold`` notice that carries the snapshot id. Cooldowns are
per player and per threshold kind, measured on the match clock.
"""

from __future__ import annotations

import copy

import pytest
import validate as contracts
from stats.service import StatsRequestError, StatsService
from stats.standing import (
    ThresholdConfig,
    ThresholdDetector,
    ThresholdFire,
)

MATCH_ID = "ngt-ald-demo01"


def player(
    player_id: str,
    *,
    x: float = 10.0,
    y: float = 10.0,
    speed_kmh: float = 0.0,
) -> dict:
    return {"player_id": player_id, "x": x, "y": y, "speed_kmh": speed_kmh}


def frame_events(fixture_events, frames) -> list[dict]:
    """Kick-off events plus tracking frames built from (time, players) pairs."""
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


def run_detector(fixture_events, frames, config: ThresholdConfig | None = None):
    events = frame_events(fixture_events, frames)
    service = StatsService(events[:3])
    detector = ThresholdDetector(service, config)
    fires: list[ThresholdFire] = []
    for event in events[3:]:
        service.add_event(event)
        fires.extend(detector.on_frame(event))
    return service, detector, fires


def test_config_defaults_match_the_requirement():
    config = ThresholdConfig()
    assert config.speed_kmh == 30.0
    assert config.distance_km == 5.0
    assert config.cooldown_ms == 60_000


@pytest.mark.parametrize("name", ["speed_kmh", "distance_km"])
@pytest.mark.parametrize("value", [0, -1, float("nan"), float("inf"), True, "30"])
def test_threshold_values_must_be_positive_finite_numbers(name, value):
    with pytest.raises(ValueError, match=name):
        ThresholdConfig(**{name: value})


@pytest.mark.parametrize("value", [0, -1, 1.5, True, "60000"])
def test_cooldown_must_be_a_positive_integer(value):
    with pytest.raises(ValueError, match="cooldown_ms"):
        ThresholdConfig(cooldown_ms=value)


def test_config_from_mapping_uses_defaults_and_rejects_unknown_keys():
    assert ThresholdConfig.from_mapping({}) == ThresholdConfig()
    assert ThresholdConfig.from_mapping({"speed_kmh": 35}) == ThresholdConfig(speed_kmh=35)
    with pytest.raises(ValueError, match="unknown threshold"):
        ThresholdConfig.from_mapping({"sprint_kmh": 20})


def test_a_speed_crossing_creates_a_minimal_snapshot_and_a_notice(fixture_events):
    frames = [
        (200, [player("p_205", speed_kmh=30.0), player("p_207", speed_kmh=29.9)]),
    ]
    service, _, fires = run_detector(fixture_events, frames)
    assert len(fires) == 1
    fire = fires[0]
    snapshot, notice = fire.snapshot, fire.notice
    assert snapshot["as_of_seq"] == 4
    assert snapshot["window"] == {"from_ms": 199, "to_ms": 200}
    assert len(snapshot["entities"]) == 1
    entity = snapshot["entities"][0]
    assert entity["subject"] == {"entity_type": "player", "entity_id": "p_205"}
    assert set(entity["metrics"]) == {"top_speed_kmh"}
    assert entity["metrics"]["top_speed_kmh"] == 30.0
    assert contracts.validate_snapshot(snapshot) == []
    assert contracts.check_snapshots([snapshot], service.events) == []

    assert notice == {
        "type": "threshold",
        "match_id": MATCH_ID,
        "seq": 4,
        "match_time_ms": 200,
        "player_id": "p_205",
        "metric": "speed_kmh",
        "snapshot_metric": "top_speed_kmh",
        "threshold": 30.0,
        "observed": 30.0,
        "snapshot_id": snapshot["snapshot_id"],
    }
    assert snapshot["snapshot_id"] == "snap_0000001"


def test_a_distance_crossing_uses_the_whole_match_distance(fixture_events):
    # 10 m per frame at 200 ms; 0.03 km is reached on the fourth frame.
    frames = [
        (200, [player("p_205", x=10, speed_kmh=10)]),
        (400, [player("p_205", x=20, speed_kmh=10)]),
        (600, [player("p_205", x=30, speed_kmh=10)]),
        (800, [player("p_205", x=40, speed_kmh=10)]),
        (1000, [player("p_205", x=50, speed_kmh=10)]),
    ]
    service, _, fires = run_detector(
        fixture_events, frames, ThresholdConfig(distance_km=0.03)
    )
    assert [fire.notice["match_time_ms"] for fire in fires] == [800]
    fire = fires[0]
    snapshot, notice = fire.snapshot, fire.notice
    assert snapshot["window"] == {"from_ms": 0, "to_ms": 800}
    assert snapshot["entities"][0]["metrics"] == {"distance_km": 0.03}
    assert notice["metric"] == "distance_km"
    assert notice["snapshot_metric"] == "distance_km"
    assert notice["threshold"] == 0.03
    assert notice["observed"] == 0.03
    assert contracts.validate_snapshot(snapshot) == []
    assert contracts.check_snapshots([snapshot], service.events) == []
    # The next frame is within the cooldown even though distance keeps growing.
    assert len(fires) == 1


def test_below_threshold_frames_do_not_allocate_snapshots(fixture_events):
    frames = [
        (200, [player("p_205", x=10, speed_kmh=10)]),
        (400, [player("p_205", x=20, speed_kmh=10)]),
        (600, [player("p_205", x=30, speed_kmh=10)]),
    ]
    service, _, fires = run_detector(fixture_events, frames)
    assert fires == []
    assert service.events[-1]["seq"] == 6


def test_distance_is_undefined_until_a_step_can_be_linked(fixture_events):
    # The first frame has no predecessor, so distance_km is undefined; it must not
    # fire or consume an id.
    frames = [
        (200, [player("p_205", x=10, speed_kmh=10)]),
        (400, [player("p_205", x=20, speed_kmh=10)]),
    ]
    service, _, fires = run_detector(
        fixture_events, frames, ThresholdConfig(distance_km=0.001)
    )
    assert [fire.notice["match_time_ms"] for fire in fires] == [400]
    assert fires[0].snapshot["snapshot_id"] == "snap_0000001"


def test_speed_cooldown_is_per_player_and_uses_match_time(fixture_events):
    fast = [player("p_205", speed_kmh=31)]
    frames = [
        (200, fast),
        (1000, fast),  # within 60 s of 200 ms
        (60_200, fast),  # exactly 60 s after 200 ms: allowed
        (120_200, fast),  # exactly 60 s after 60_200 ms: allowed
    ]
    _, detector, fires = run_detector(fixture_events, frames)
    assert [fire.notice["match_time_ms"] for fire in fires] == [200, 60_200, 120_200]
    assert [fire.snapshot["snapshot_id"] for fire in fires] == [
        "snap_0000001",
        "snap_0000002",
        "snap_0000003",
    ]
    assert detector.last_fire_ms("p_205", "speed_kmh") == 120_200


def test_cooldown_is_independent_per_player_and_per_threshold(fixture_events):
    frames = [
        (200, [player("p_205", speed_kmh=31), player("p_207", speed_kmh=31)]),
        (400, [player("p_205", speed_kmh=31), player("p_207", speed_kmh=31)]),
        (60_200, [player("p_205", speed_kmh=31), player("p_207", speed_kmh=31)]),
    ]
    _, detector, fires = run_detector(fixture_events, frames)
    assert [fire.notice["player_id"] for fire in fires] == [
        "p_205",
        "p_207",
        "p_205",
        "p_207",
    ]
    assert [fire.notice["match_time_ms"] for fire in fires] == [
        200,
        200,
        60_200,
        60_200,
    ]
    assert detector.last_fire_ms("p_205", "speed_kmh") == 60_200
    assert detector.last_fire_ms("p_207", "speed_kmh") == 60_200
    assert detector.last_fire_ms("p_205", "distance_km") is None


def test_speed_and_distance_can_fire_together_with_separate_cooldowns(fixture_events):
    # At 800 ms the player has moved 30 m and is also over the speed threshold.
    frames = [
        (200, [player("p_205", x=10, speed_kmh=10)]),
        (400, [player("p_205", x=20, speed_kmh=10)]),
        (600, [player("p_205", x=30, speed_kmh=10)]),
        (800, [player("p_205", x=40, speed_kmh=31)]),
    ]
    _, detector, fires = run_detector(
        fixture_events, frames, ThresholdConfig(distance_km=0.03)
    )
    assert [fire.notice["metric"] for fire in fires] == ["speed_kmh", "distance_km"]
    assert [fire.notice["match_time_ms"] for fire in fires] == [800, 800]
    assert len({fire.snapshot["snapshot_id"] for fire in fires}) == 2
    assert detector.last_fire_ms("p_205", "speed_kmh") == 800
    assert detector.last_fire_ms("p_205", "distance_km") == 800


def test_frame_order_and_multiple_players_are_deterministic(fixture_events):
    frames = [
        (200, [player("p_207", speed_kmh=31), player("p_205", speed_kmh=32)]),
    ]
    _, _, fires = run_detector(fixture_events, frames)
    assert [fire.notice["player_id"] for fire in fires] == ["p_207", "p_205"]
    assert [fire.snapshot["snapshot_id"] for fire in fires] == [
        "snap_0000001",
        "snap_0000002",
    ]


def test_non_frame_events_and_zero_time_frames_do_not_fire(fixture_events):
    frames = [(0, [player("p_205", speed_kmh=31)])]
    events = frame_events(fixture_events, frames)
    service = StatsService(events[:3])
    detector = ThresholdDetector(service)
    assert detector.on_frame(fixture_events[3]) == []
    service.add_event(events[3])
    assert detector.on_frame(events[3]) == []
    assert detector.last_fire_ms("p_205", "speed_kmh") is None

    events = frame_events(fixture_events, [(200, [player("p_205", speed_kmh=31)])])
    service = StatsService(events[:3])
    detector = ThresholdDetector(service)
    service.add_event(events[3])
    fires = detector.on_frame(events[3])
    assert len(fires) == 1


def test_frame_replays_are_noops_and_backwards_frames_fail(fixture_events):
    frames = [
        (200, [player("p_205", speed_kmh=31)]),
        (60_200, [player("p_205", speed_kmh=31)]),
    ]
    events = frame_events(fixture_events, frames)
    service = StatsService(events[:3])
    detector = ThresholdDetector(service)
    service.add_event(events[3])
    assert len(detector.on_frame(events[3])) == 1
    assert detector.on_frame(events[3]) == []
    service.add_event(events[4])
    assert len(detector.on_frame(events[4])) == 1
    with pytest.raises(ValueError, match="arrived after"):
        detector.on_frame(events[3])


def test_a_later_player_failure_does_not_lose_an_earlier_notice(
    fixture_events, monkeypatch
):
    frames = [
        (200, [player("p_205", speed_kmh=31), player("p_207", speed_kmh=31)]),
    ]
    events = frame_events(fixture_events, frames)
    service = StatsService(events[:3])
    detector = ThresholdDetector(service)
    service.add_event(events[3])
    original = service.snapshot
    calls = 0

    def flaky(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise StatsRequestError("transient failure")
        return original(*args, **kwargs)

    monkeypatch.setattr(service, "snapshot", flaky)
    with pytest.raises(StatsRequestError, match="transient"):
        detector.on_frame(events[3])
    assert detector.last_fire_ms("p_205", "speed_kmh") is None
    assert detector.last_fire_ms("p_207", "speed_kmh") is None

    monkeypatch.setattr(service, "snapshot", original)
    fires = detector.on_frame(events[3])
    assert [fire.notice["player_id"] for fire in fires] == ["p_205", "p_207"]
    assert [fire.snapshot["snapshot_id"] for fire in fires] == [
        "snap_0000001",
        "snap_0000002",
    ]


def test_distance_cooldown_is_per_player_and_allows_exactly_sixty_seconds(
    fixture_events,
):
    frames = [
        (200, [player("p_205", x=10), player("p_207", x=10)]),
        (400, [player("p_205", x=20), player("p_207", x=20)]),
        (600, [player("p_205", x=30), player("p_207", x=30)]),
        (60_600, [player("p_205", x=40), player("p_207", x=40)]),
    ]
    _, detector, fires = run_detector(
        fixture_events, frames, ThresholdConfig(distance_km=0.02)
    )
    assert [
        (fire.notice["player_id"], fire.notice["match_time_ms"]) for fire in fires
    ] == [
        ("p_205", 600),
        ("p_207", 600),
        ("p_205", 60_600),
        ("p_207", 60_600),
    ]
    assert detector.last_fire_ms("p_205", "distance_km") == 60_600
    assert detector.last_fire_ms("p_207", "distance_km") == 60_600


def test_distance_detection_does_not_recompute_every_player_every_frame(
    fixture_events, monkeypatch
):
    player_ids = [entry["player_id"] for entry in fixture_events[0]["payload"]["players"]]
    frames = []
    for index in range(301):
        match_time_ms = 200 * (index + 1)
        players = [
            player(
                player_id,
                x=10.0 + 0.1 * (index % 50),
                y=10.0 + 0.1 * rank,
                speed_kmh=10.0,
            )
            for rank, player_id in enumerate(player_ids)
        ]
        frames.append((match_time_ms, players))
    events = frame_events(fixture_events, frames)
    service = StatsService(events[:3])
    detector = ThresholdDetector(service, ThresholdConfig(distance_km=5.0))
    original = service.recompute
    calls = 0

    def counting(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(service, "recompute", counting)
    fires = []
    for event in events[3:]:
        service.add_event(event, validated=True)
        fires.extend(detector.on_frame(event))
    assert fires == []
    assert calls == 0


def test_distance_trigger_uses_the_rounded_published_value(fixture_events):
    # Two 9.995 m steps are 19.99 m; stats_ref publishes that as 0.02 km.
    frames = [
        (200, [player("p_205", x=10, speed_kmh=10)]),
        (400, [player("p_205", x=19.995, speed_kmh=10)]),
        (600, [player("p_205", x=29.99, speed_kmh=10)]),
    ]
    service, _, fires = run_detector(
        fixture_events, frames, ThresholdConfig(distance_km=0.02)
    )
    assert [fire.notice["match_time_ms"] for fire in fires] == [600]
    assert fires[0].snapshot["entities"][0]["metrics"] == {"distance_km": 0.02}
    assert contracts.check_snapshots([fires[0].snapshot], service.events) == []


def test_a_distance_crossing_in_a_skipped_frame_is_replayed(fixture_events):
    # The service holds seq 4..13; the detector first sees the old seq 4 and then
    # the live seq 13. The nine intermediate steps must still count.
    frames = [
        (200 * (index + 1), [player("p_205", x=10 + 3 * index, speed_kmh=10)])
        for index in range(10)
    ]
    events = frame_events(fixture_events, frames)
    service = StatsService(events[:3])
    for event in events[3:]:
        service.add_event(event, validated=True)
    detector = ThresholdDetector(service, ThresholdConfig(distance_km=0.027))
    assert detector.on_frame(events[3]) == []
    fires = detector.on_frame(events[12])
    assert [fire.notice["match_time_ms"] for fire in fires] == [2000]
    assert fires[0].snapshot["entities"][0]["metrics"] == {"distance_km": 0.027}
    assert contracts.check_snapshots([fires[0].snapshot], service.events) == []


def test_distance_links_a_step_at_exactly_the_maximum_frame_gap(fixture_events):
    # tracking_hz=5, FRAME_GAP_FACTOR=1.5, so 300 ms is still one linked step.
    frames = [
        (200, [player("p_205", x=10, speed_kmh=10)]),
        (500, [player("p_205", x=20, speed_kmh=10)]),
    ]
    _, _, fires = run_detector(
        fixture_events, frames, ThresholdConfig(distance_km=0.01)
    )
    assert [fire.notice["match_time_ms"] for fire in fires] == [500]


def test_distance_seed_covers_history_before_the_first_delivered_frame(
    fixture_events,
):
    frames = [
        (200, [player("p_205", x=10, speed_kmh=10)]),
        (400, [player("p_205", x=20, speed_kmh=10)]),
        (600, [player("p_205", x=30, speed_kmh=10)]),
    ]
    events = frame_events(fixture_events, frames)
    service = StatsService(events[:3])
    for event in events[3:]:
        service.add_event(event, validated=True)
    detector = ThresholdDetector(service, ThresholdConfig(distance_km=0.02))
    fires = detector.on_frame(events[5])
    assert [fire.notice["match_time_ms"] for fire in fires] == [600]
    assert fires[0].snapshot["entities"][0]["metrics"] == {"distance_km": 0.02}


def test_a_retry_after_a_gap_does_not_double_count_distance(
    fixture_events, monkeypatch
):
    frames = [
        (200 + 200 * index, [player("p_205", x=10 + 10 * index)])
        for index in range(5)
    ]
    events = frame_events(fixture_events, frames)
    service = StatsService(events[:3])
    for event in events[3:]:
        service.add_event(event, validated=True)
    detector = ThresholdDetector(
        service, ThresholdConfig(speed_kmh=999, distance_km=0.02)
    )
    assert detector.on_frame(events[3]) == []

    original = service.recompute
    calls = 0

    def flaky(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise StatsRequestError("transient failure")
        return original(*args, **kwargs)

    monkeypatch.setattr(service, "recompute", flaky)
    with pytest.raises(StatsRequestError, match="transient"):
        detector.on_frame(events[7])
    assert detector.last_fire_ms("p_205", "distance_km") is None

    monkeypatch.setattr(service, "recompute", original)
    fires = detector.on_frame(events[7])
    assert [
        (fire.notice["match_time_ms"], fire.notice["observed"]) for fire in fires
    ] == [(1000, 0.04)]
    assert detector._distance_m["p_205"] / 1000.0 == pytest.approx(0.04, abs=1e-9)


def test_a_failure_during_gap_replay_does_not_double_count_on_retry(
    fixture_events, monkeypatch
):
    frames = [
        (200 + 200 * index, [player("p_205", x=10 + 10 * index)])
        for index in range(5)
    ]
    events = frame_events(fixture_events, frames)
    service = StatsService(events[:3])
    for event in events[3:]:
        service.add_event(event, validated=True)
    detector = ThresholdDetector(
        service, ThresholdConfig(speed_kmh=999, distance_km=0.02)
    )
    assert detector.on_frame(events[3]) == []

    original = detector._update_distance
    calls = 0

    def flaky(event):
        nonlocal calls
        calls += 1
        if calls == 3:
            raise RuntimeError("transient failure")
        return original(event)

    monkeypatch.setattr(detector, "_update_distance", flaky)
    with pytest.raises(RuntimeError, match="transient"):
        detector.on_frame(events[7])
    monkeypatch.setattr(detector, "_update_distance", original)

    fires = detector.on_frame(events[7])
    assert [
        (fire.notice["match_time_ms"], fire.notice["observed"]) for fire in fires
    ] == [(1000, 0.04)]
    assert detector._distance_m["p_205"] / 1000.0 == pytest.approx(0.04, abs=1e-9)


def test_a_gap_crossing_is_not_lost_when_the_player_leaves(fixture_events):
    frames = []
    for index in range(7):
        players = [player("p_207", x=10)]
        if index < 6:
            players.insert(0, player("p_205", x=10 + 10 * index))
        frames.append((200 + 200 * index, players))
    events = frame_events(fixture_events, frames)
    service = StatsService(events[:3])
    for event in events[3:]:
        service.add_event(event, validated=True)
    detector = ThresholdDetector(
        service, ThresholdConfig(speed_kmh=999, distance_km=0.05)
    )
    assert detector.on_frame(events[3]) == []
    fires = detector.on_frame(events[9])
    assert [fire.notice["player_id"] for fire in fires] == ["p_205"]
    assert fires[0].notice["observed"] == 0.05
    assert fires[0].snapshot["entities"][0]["metrics"] == {"distance_km": 0.05}
    assert contracts.validate_snapshot(fires[0].snapshot) == []
    assert contracts.check_snapshots([fires[0].snapshot], service.events) == []


@pytest.mark.parametrize(
    ("distance_m", "threshold", "fires"),
    [
        (19.4, 0.0192, True),
        (19.4, 0.0195, False),
        (19.95, 0.0199, True),
        (19.95, 0.0200, False),
    ],
)
def test_distance_trigger_pins_four_decimal_places(
    fixture_events, distance_m, threshold, fires
):
    frames = [
        (200, [player("p_205", x=10, speed_kmh=0)]),
        (400, [player("p_205", x=10 + distance_m, speed_kmh=0)]),
    ]
    service, _, produced = run_detector(
        fixture_events, frames, ThresholdConfig(speed_kmh=999, distance_km=threshold)
    )
    published = service.recompute(
        {"entity_type": "player", "entity_id": "p_205"},
        "distance_km",
        {"from_ms": 0, "to_ms": 400},
        5,
        match_id=service.match_id,
    )["value"]
    if fires:
        assert [
            (fire.notice["match_time_ms"], fire.notice["observed"])
            for fire in produced
        ] == [(400, published)]
        assert published >= threshold
    else:
        assert produced == []
        assert published is None or published < threshold


def test_a_failed_snapshot_does_not_start_the_cooldown(fixture_events, monkeypatch):
    frames = [
        (200, [player("p_205", speed_kmh=31)]),
        (400, [player("p_205", speed_kmh=31)]),
    ]
    events = frame_events(fixture_events, frames)
    service = StatsService(events[:3])
    detector = ThresholdDetector(service)
    original = service.snapshot
    calls = 0

    def flaky(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise StatsRequestError("transient failure")
        return original(*args, **kwargs)

    monkeypatch.setattr(service, "snapshot", flaky)
    service.add_event(events[3])
    with pytest.raises(StatsRequestError, match="transient"):
        detector.on_frame(events[3])
    assert detector.last_fire_ms("p_205", "speed_kmh") is None

    service.add_event(events[4])
    fires = detector.on_frame(events[4])
    assert [fire.notice["match_time_ms"] for fire in fires] == [400]
    assert detector.last_fire_ms("p_205", "speed_kmh") == 400


def test_custom_thresholds_are_honoured(fixture_events):
    frames = [
        (200, [player("p_205", speed_kmh=35)]),
        (400, [player("p_205", speed_kmh=41)]),
    ]
    _, _, fires = run_detector(fixture_events, frames, ThresholdConfig(speed_kmh=40))
    assert [fire.notice["match_time_ms"] for fire in fires] == [400]
    assert fires[0].notice["threshold"] == 40


def test_threshold_documents_are_json_serializable_and_validated(fixture_events):
    import json

    frames = [(200, [player("p_205", speed_kmh=31)])]
    service, _, fires = run_detector(fixture_events, frames)
    assert len(fires) == 1
    encoded = json.dumps(fires[0].notice, allow_nan=False)
    assert json.loads(encoded) == fires[0].notice
    assert contracts.validate_snapshot(fires[0].snapshot) == []
    assert contracts.check_snapshots([fires[0].snapshot], service.events) == []
