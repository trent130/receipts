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


class StandingError(RuntimeError):
    """The event cannot be lined up with the service stream: missing or non-gapless."""


class StandingScheduler:
    """Per-match standing snapshot policy, driven by ingested events."""

    def __init__(
        self,
        service: StatsService,
        *,
        rolling_window_ms: int = ROLLING_WINDOW_MS,
        refresh_interval_ms: int = REFRESH_INTERVAL_MS,
        start_after_seq: int = 0,
    ) -> None:
        self._service = service
        self._rolling_window_ms = _positive_int(rolling_window_ms, "rolling_window_ms")
        self._refresh_interval_ms = _positive_int(
            refresh_interval_ms, "refresh_interval_ms"
        )
        known_events = len(service.events)
        if (
            not isinstance(start_after_seq, int)
            or isinstance(start_after_seq, bool)
            or start_after_seq < 0
            or start_after_seq > known_events
        ):
            raise ValueError(
                f"start_after_seq must be an integer between 0 and {known_events}"
            )
        self._next_seq = start_after_seq + 1
        self._last_refresh_seq: int | None = None
        self._last_refresh_ms: int | None = None

    @property
    def rolling_window_ms(self) -> int:
        return self._rolling_window_ms

    @property
    def refresh_interval_ms(self) -> int:
        return self._refresh_interval_ms

    @property
    def next_seq(self) -> int:
        return self._next_seq

    @property
    def last_refresh_seq(self) -> int | None:
        return self._last_refresh_seq

    @property
    def last_refresh_ms(self) -> int | None:
        return self._last_refresh_ms

    def on_event(self, event: Mapping[str, Any]) -> list[dict[str, Any]]:
        """Process events up to this one and return every snapshot that became due.

        The default cursor is 0: a scheduler attached to a service that already holds
        events replays them from seq 1, so nothing is silently skipped. Pass
        ``start_after_seq`` to resume after events that were already published.

        Events are processed in sequence. A true replay (``seq`` below the next
        expected one) emits nothing; a gap is filled from the service's stream rather
        than dropped. A failed build rolls the whole catch-up batch back to its first
        event, so the next call retries it and no earlier document is lost.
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
        if seq < self._next_seq:
            return []
        available = self._service.events
        if seq > len(available):
            raise StandingError(
                f"event seq {seq} is not in the service stream (1..{len(available)})"
            )

        pending = available[self._next_seq - 1 : seq]
        if [item.get("seq") for item in pending] != list(
            range(self._next_seq, seq + 1)
        ):
            raise StandingError(
                f"service stream does not contain a gapless run ending at seq {seq}"
            )

        documents: list[dict[str, Any]] = []
        caught_up = seq > self._next_seq
        start_next = self._next_seq
        start_refresh_seq = self._last_refresh_seq
        start_refresh_ms = self._last_refresh_ms
        try:
            for index, pending_event in enumerate(pending):
                # The event the caller just delivered is always refreshed when it
                # closes a gap, even if it is a tracking frame: that is the resume
                # point (unless it is at 0 ms, where no non-empty window exists).
                force = caught_up and index == len(pending) - 1
                documents.extend(self._process(pending_event, force=force))
        except Exception:
            # All-or-nothing: the retry must rebuild the whole batch, otherwise a
            # document built before the failure would never be returned.
            self._next_seq = start_next
            self._last_refresh_seq = start_refresh_seq
            self._last_refresh_ms = start_refresh_ms
            raise
        return documents

    def _process(
        self, event: Mapping[str, Any], *, force: bool = False
    ) -> list[dict[str, Any]]:
        seq = event["seq"]
        match_time_ms = event["match_time_ms"]

        # A window must be non-empty: the metadata and kick-off events sit at 0 ms and
        # cannot produce a snapshot yet. They are still marked processed.
        if match_time_ms == 0:
            self._next_seq = seq + 1
            return []

        is_non_frame = event.get("type") != "tracking_frame"
        is_due = (
            force
            or self._last_refresh_ms is None
            or match_time_ms - self._last_refresh_ms >= self._refresh_interval_ms
        )
        if not (is_non_frame or is_due):
            self._next_seq = seq + 1
            return []

        documents = self._build(seq, match_time_ms)
        self._next_seq = seq + 1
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
