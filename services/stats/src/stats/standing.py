"""Standing snapshot scheduler (requirements 1.1 and 2.1).

The scheduler decides *when* a standing snapshot is due; ``StatsService`` decides what
goes in it. A refresh produces two documents, each covering both teams:

* a rolling window ending at the trigger event (five minutes by default);
* the whole match so far.

Triggers are every non-frame event and, when the stream is only tracking frames, at
least once per 30 seconds of match time. The scheduler only observes events that the
caller has already ingested into the service, so ``as_of_seq`` always exists.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .service import StatsService

ROLLING_WINDOW_MS = 300_000
REFRESH_INTERVAL_MS = 30_000

# control, pressure and rhythm index, possession, xG, shots (requirement 2.1)
STANDING_TEAM_METRICS = (
    "control_index",
    "pressure_index",
    "rhythm_index",
    "possession_pct",
    "xg",
    "shots",
)


def _positive_int(value: Any, name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


class StandingScheduler:
    """Per-match standing snapshot policy, driven by ingested events."""

    def __init__(
        self,
        service: StatsService,
        *,
        rolling_window_ms: int = ROLLING_WINDOW_MS,
        refresh_interval_ms: int = REFRESH_INTERVAL_MS,
    ) -> None:
        self._service = service
        self._rolling_window_ms = _positive_int(rolling_window_ms, "rolling_window_ms")
        self._refresh_interval_ms = _positive_int(
            refresh_interval_ms, "refresh_interval_ms"
        )
        self._last_seq = 0
        self._last_refresh_seq: int | None = None
        self._last_refresh_ms: int | None = None

    @property
    def rolling_window_ms(self) -> int:
        return self._rolling_window_ms

    @property
    def refresh_interval_ms(self) -> int:
        return self._refresh_interval_ms

    @property
    def last_refresh_seq(self) -> int | None:
        return self._last_refresh_seq

    @property
    def last_refresh_ms(self) -> int | None:
        return self._last_refresh_ms

    def on_event(self, event: Mapping[str, Any]) -> list[dict[str, Any]]:
        """Return the snapshots due at this event, or an empty list.

        The event must already be part of the service's stream. Replaying an event
        (``seq`` at or below the last processed one) emits nothing, so retries cannot
        duplicate documents. A failed build leaves the refresh state untouched, so the
        same event can be retried.
        """
        seq = event.get("seq")
        match_time_ms = event.get("match_time_ms")
        if not isinstance(seq, int) or isinstance(seq, bool) or seq < 1:
            raise ValueError("event seq must be a positive integer")
        if (
            not isinstance(match_time_ms, int)
            or isinstance(match_time_ms, bool)
            or match_time_ms < 0
        ):
            raise ValueError("event match_time_ms must be a non-negative integer")
        if seq <= self._last_seq:
            return []

        # A window must be non-empty: the metadata and kick-off events sit at 0 ms and
        # cannot produce a snapshot yet. They still advance the replay guard.
        if match_time_ms == 0:
            self._last_seq = seq
            return []

        is_non_frame = event.get("type") != "tracking_frame"
        is_due = (
            self._last_refresh_ms is None
            or match_time_ms - self._last_refresh_ms >= self._refresh_interval_ms
        )
        if not (is_non_frame or is_due):
            self._last_seq = seq
            return []

        documents = self._build(seq, match_time_ms)
        self._last_seq = seq
        self._last_refresh_seq = seq
        self._last_refresh_ms = match_time_ms
        return documents

    def _build(self, as_of_seq: int, match_time_ms: int) -> list[dict[str, Any]]:
        rolling_from = max(0, match_time_ms - self._rolling_window_ms)
        windows = [{"from_ms": 0, "to_ms": match_time_ms}]
        if rolling_from > 0:
            # While the match is younger than the rolling window both windows are the
            # same window. Emit it once so one id is never published twice.
            windows.insert(0, {"from_ms": rolling_from, "to_ms": match_time_ms})
        requests = [
            {
                "subject": {"entity_type": "team", "entity_id": team_id},
                "metrics": list(STANDING_TEAM_METRICS),
            }
            for team_id in self._service.teams
        ]
        match_id = self._service.match_id
        return [
            self._service.snapshot(match_id, as_of_seq, window, requests)
            for window in windows
        ]
