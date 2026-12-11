"""Deterministic replay clock for the fixture match.

The controller is a pure state machine over an injectable monotonic clock, so
tests can drive it without sleeping. It never rewinds the match: seek is the
only way to move backwards and it is an explicit user action.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime

ALLOWED_SPEEDS = (1.0, 5.0, 20.0, 60.0)
ACTIONS = ("play", "pause", "speed", "seek")


def _iso_utc(epoch_seconds: float) -> str:
    """Wall-clock timestamp, the only non-deterministic field we emit."""
    dt = datetime.fromtimestamp(epoch_seconds, tz=UTC)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


class ReplayController:
    def __init__(
        self,
        duration_ms: int,
        *,
        speed: float = 1.0,
        playing: bool = False,
        time_source: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        if duration_ms < 0:
            raise ValueError("duration_ms must be >= 0")
        if speed not in ALLOWED_SPEEDS:
            raise ValueError(f"speed must be one of {ALLOWED_SPEEDS}")
        self._duration = duration_ms
        self._speed = speed
        self._playing = playing
        self._time = time_source
        self._wall = wall_clock
        self._base_ms = 0.0
        self._anchor = time_source()
        self._lock = threading.Lock()

    # ---------------------------------------------------------------- position
    def _raw_position(self) -> float:
        if not self._playing:
            return self._base_ms
        elapsed = max(0.0, self._time() - self._anchor)
        return self._base_ms + elapsed * 1000.0 * self._speed

    def _hold(self) -> None:
        """Freeze the current position into the base before changing motion."""
        self._base_ms = self._raw_position()
        self._anchor = self._time()

    def position_ms(self) -> int:
        with self._lock:
            return int(min(max(self._raw_position(), 0.0), float(self._duration)))

    @property
    def duration_ms(self) -> int:
        return self._duration

    @property
    def playing(self) -> bool:
        with self._lock:
            return self._playing

    @property
    def speed(self) -> float:
        with self._lock:
            return self._speed

    def at_end(self) -> bool:
        return self.position_ms() >= self._duration

    # ----------------------------------------------------------------- control
    def play(self) -> dict:
        with self._lock:
            if not self._playing:
                if self._raw_position() >= self._duration:
                    self._base_ms = 0.0
                self._anchor = self._time()
                self._playing = True
        return self.state()

    def pause(self) -> dict:
        with self._lock:
            if self._playing:
                self._hold()
                self._playing = False
        return self.state()

    def set_speed(self, speed: float) -> dict:
        if isinstance(speed, bool) or speed not in ALLOWED_SPEEDS:
            raise ValueError(f"speed must be one of {ALLOWED_SPEEDS}")
        with self._lock:
            self._hold()
            self._speed = float(speed)
        return self.state()

    def seek(self, match_time_ms: int) -> dict:
        if isinstance(match_time_ms, bool) or not isinstance(match_time_ms, int):
            raise ValueError("match_time_ms must be an integer")
        with self._lock:
            self._base_ms = float(min(max(match_time_ms, 0), self._duration))
            self._anchor = self._time()
        return self.state()

    def control(
        self, action: str, *, speed: float | None = None, match_time_ms: int | None = None
    ) -> dict:
        if action == "play":
            return self.play()
        if action == "pause":
            return self.pause()
        if action == "speed":
            if speed is None:
                raise ValueError("speed is required for action 'speed'")
            return self.set_speed(speed)
        if action == "seek":
            if match_time_ms is None:
                raise ValueError("match_time_ms is required for action 'seek'")
            return self.seek(match_time_ms)
        raise ValueError(f"unknown action {action!r}; expected one of {ACTIONS}")

    # ------------------------------------------------------------------- views
    def state(self) -> dict:
        with self._lock:
            position = int(min(max(self._raw_position(), 0.0), float(self._duration)))
            return {
                "playing": self._playing,
                "speed": self._speed,
                "position_ms": position,
                "duration_ms": self._duration,
            }

    def clock(self) -> dict:
        state = self.state()
        state["server_time"] = _iso_utc(self._wall())
        return state
