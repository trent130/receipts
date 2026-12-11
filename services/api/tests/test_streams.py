"""SSE framing and replay-driven iterators, drained deterministically."""

from __future__ import annotations

import json

import pytest

from api import sse
from api.fixtures import load_world
from api.replay import ReplayController


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def time(self) -> float:
        return self.now

    def wall(self) -> float:
        return 1_700_000_000.0

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def _parse(frames: list[str]) -> list[tuple[str, dict]]:
    parsed = []
    for frame in frames:
        lines = dict(line.split(": ", 1) for line in frame.strip().splitlines() if ": " in line)
        parsed.append((lines["event"], json.loads(lines["data"])))
    return parsed


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def world():
    return load_world()


def test_sse_framing_is_deterministic():
    frame = sse.sse("event", {"b": 2, "a": "héllo"}, event_id=7)
    assert frame == 'id: 7\nevent: event\ndata: {"a":"héllo","b":2}\n\n'


def test_event_stream_replays_everything_at_the_end(clock, world):
    replay = ReplayController(world.duration_ms, time_source=clock.time, wall_clock=clock.wall)
    replay.seek(world.duration_ms)
    frames = list(sse.event_stream(replay, world.events, sleep=clock.sleep))
    parsed = _parse(frames)
    events = [data for event, data in parsed if event == "event"]
    assert [e["seq"] for e in events] == [e["seq"] for e in world.events]
    assert parsed[-1][0] == "end"
    assert parsed[-1][1]["reason"] == "complete"


def test_event_stream_resumes_after_a_seq(clock, world):
    replay = ReplayController(world.duration_ms, time_source=clock.time, wall_clock=clock.wall)
    replay.seek(world.duration_ms)
    frames = list(sse.event_stream(replay, world.events, since_seq=10, sleep=clock.sleep))
    events = [data for event, data in _parse(frames) if event == "event"]
    assert events[0]["seq"] == 11
    assert len(events) == len(world.events) - 10


def test_event_stream_honours_a_limit(clock, world):
    replay = ReplayController(world.duration_ms, time_source=clock.time, wall_clock=clock.wall)
    replay.seek(world.duration_ms)
    parsed = _parse(list(sse.event_stream(replay, world.events, limit=3, sleep=clock.sleep)))
    assert len([1 for event, _ in parsed if event == "event"]) == 3
    assert parsed[-1] == ("end", {"reason": "limit", "last_seq": 3})


def test_event_stream_waits_while_paused_before_the_end(clock, world):
    replay = ReplayController(world.duration_ms, time_source=clock.time, wall_clock=clock.wall)
    frames = []
    generator = sse.event_stream(replay, world.events, sleep=clock.sleep)
    for frame in generator:
        frames.append(frame)
        if len(frames) == 6:  # state, seq 1-3 (all at t=0), clock, clock
            break
    parsed = _parse(frames)
    assert parsed[0][0] == "state"
    assert [data["seq"] for event, data in parsed if event == "event"] == [1, 2, 3]
    assert parsed[-1][0] == "clock"


def test_overlay_stream_emits_each_start_once(clock, world):
    from api.views import overlay_view

    profiles = world.profiles
    items = overlay_view(world, profiles, "prof_analyst_en", demo_mode=True)
    replay = ReplayController(world.duration_ms, time_source=clock.time, wall_clock=clock.wall)
    replay.seek(world.duration_ms)
    parsed = _parse(list(sse.overlay_stream(replay, items, sleep=clock.sleep)))
    emitted = [data for event, data in parsed if event == "overlay"]
    assert [e["overlay"]["overlay_id"] for e in emitted] == [
        i["overlay"]["overlay_id"] for i in items
    ]
    assert parsed[-1][0] == "end"


def test_overlay_stream_since_ms_skips_earlier(clock, world):
    from api.views import overlay_view

    items = overlay_view(world, world.profiles, "prof_analyst_en", demo_mode=True)
    replay = ReplayController(world.duration_ms, time_source=clock.time, wall_clock=clock.wall)
    replay.seek(world.duration_ms)
    cutoff = items[-1]["start_ms"]
    parsed = _parse(list(sse.overlay_stream(replay, items, since_ms=cutoff, sleep=clock.sleep)))
    emitted = [data for event, data in parsed if event == "overlay"]
    assert [e["start_ms"] for e in emitted] == [cutoff]


def test_state_stream_is_bounded(clock):
    replay = ReplayController(1000, time_source=clock.time, wall_clock=clock.wall)
    parsed = _parse(list(sse.state_stream(replay, limit=2, sleep=clock.sleep)))
    assert [event for event, _ in parsed] == ["state", "clock", "clock"]
