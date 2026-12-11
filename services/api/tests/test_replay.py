"""Replay clock: pure state machine, driven by a fake monotonic clock."""

from __future__ import annotations

import pytest

from api.replay import ALLOWED_SPEEDS, ReplayController


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def time(self) -> float:
        return self.now

    def wall(self) -> float:
        return 1_700_000_000.0


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


def controller(clock, duration=60_000, **kwargs) -> ReplayController:
    return ReplayController(duration, time_source=clock.time, wall_clock=clock.wall, **kwargs)


def test_starts_paused_at_zero(clock):
    replay = controller(clock)
    assert replay.state() == {
        "playing": False,
        "speed": 1.0,
        "position_ms": 0,
        "duration_ms": 60_000,
    }


def test_play_advances_with_real_time(clock):
    replay = controller(clock)
    replay.play()
    clock.now += 2.5
    assert replay.position_ms() == 2500


def test_pause_holds_the_position(clock):
    replay = controller(clock)
    replay.play()
    clock.now += 1.0
    replay.pause()
    clock.now += 10.0
    assert replay.position_ms() == 1000
    assert replay.state()["playing"] is False


def test_speed_scales_elapsed_time(clock):
    replay = controller(clock)
    replay.set_speed(20)
    replay.play()
    clock.now += 1.0
    assert replay.position_ms() == 20_000


def test_speed_change_keeps_position(clock):
    replay = controller(clock)
    replay.play()
    clock.now += 1.0
    replay.set_speed(5)
    assert replay.position_ms() == 1000
    clock.now += 1.0
    assert replay.position_ms() == 6000


def test_seek_clamps_and_rewinds_explicitly(clock):
    replay = controller(clock)
    replay.seek(30_000)
    assert replay.position_ms() == 30_000
    replay.seek(999_999)
    assert replay.position_ms() == 60_000
    replay.seek(-5)
    assert replay.position_ms() == 0


def test_play_at_end_restarts(clock):
    replay = controller(clock)
    replay.seek(60_000)
    replay.play()
    assert replay.position_ms() == 0


@pytest.mark.parametrize("speed", ALLOWED_SPEEDS)
def test_allowed_speeds(clock, speed):
    assert controller(clock).set_speed(speed)["speed"] == speed


def test_rejects_unknown_speed(clock):
    with pytest.raises(ValueError, match="speed"):
        controller(clock).set_speed(2)


def test_rejects_bool_masquerading_as_a_number(clock):
    with pytest.raises(ValueError, match="match_time_ms"):
        controller(clock).seek(True)
    with pytest.raises(ValueError, match="speed"):
        controller(clock).set_speed(True)


def test_rejects_unknown_action(clock):
    with pytest.raises(ValueError, match="action"):
        controller(clock).control("rewind")


def test_control_requires_its_argument(clock):
    with pytest.raises(ValueError, match="speed"):
        controller(clock).control("speed")
    with pytest.raises(ValueError, match="match_time_ms"):
        controller(clock).control("seek")


def test_clock_carries_wall_time(clock):
    payload = controller(clock).clock()
    assert payload["server_time"] == "2023-11-14T22:13:20.000Z"
    assert payload["position_ms"] == 0
