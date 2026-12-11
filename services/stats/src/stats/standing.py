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

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import stats_ref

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
        last_refresh_seq: int | None = None,
        last_refresh_ms: int | None = None,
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
        if last_refresh_seq is None:
            if last_refresh_ms is not None:
                raise ValueError("last_refresh_ms requires last_refresh_seq")
        else:
            if (
                not isinstance(last_refresh_seq, int)
                or isinstance(last_refresh_seq, bool)
                or last_refresh_seq < 1
                or last_refresh_seq > known_events
            ):
                raise ValueError(
                    f"last_refresh_seq must be an integer between 1 and {known_events}"
                )
            if (
                not isinstance(last_refresh_ms, int)
                or isinstance(last_refresh_ms, bool)
                or last_refresh_ms <= 0
            ):
                raise ValueError("last_refresh_ms must be a positive integer")
            actual_ms = service.events[last_refresh_seq - 1]["match_time_ms"]
            if actual_ms != last_refresh_ms:
                raise ValueError(
                    "last_refresh_ms does not match the event at last_refresh_seq"
                )
        self._next_seq = start_after_seq + 1
        self._last_refresh_seq = last_refresh_seq
        self._last_refresh_ms = last_refresh_ms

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


def _positive_number(value: Any, name: str) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= 0
    ):
        raise ValueError(f"{name} must be a positive finite number")
    return float(value)


@dataclass(frozen=True, slots=True)
class ThresholdConfig:
    """Configured speed and distance thresholds plus the per-player cooldown."""

    speed_kmh: float = 30.0
    distance_km: float = 5.0
    cooldown_ms: int = 60_000

    def __post_init__(self) -> None:
        _positive_number(self.speed_kmh, "speed_kmh")
        _positive_number(self.distance_km, "distance_km")
        _positive_int(self.cooldown_ms, "cooldown_ms")

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> ThresholdConfig:
        if not isinstance(data, Mapping):
            raise ValueError("threshold config must be a mapping")
        unknown = set(data) - {"speed_kmh", "distance_km", "cooldown_ms"}
        if unknown:
            raise ValueError(f"unknown threshold keys: {', '.join(sorted(unknown))}")
        return cls(**data)


@dataclass(frozen=True, slots=True)
class ThresholdFire:
    """One minimal snapshot and the notice that cites it."""

    snapshot: dict[str, Any]
    notice: dict[str, Any]


class ThresholdDetector:
    """Turn tracking-frame speed and distance crossings into cited snapshots.

    Speed is checked on the frame's own ``speed_kmh``. Distance is cumulative over the
    whole match, so it is read from ``recompute`` rather than recomputed here; that keeps
    the notice value identical to the snapshot value. Cooldowns are keyed by player and
    threshold kind and measured on the match clock.
    """

    def __init__(
        self,
        service: StatsService,
        config: ThresholdConfig | None = None,
    ) -> None:
        self._service = service
        self._config = config if config is not None else ThresholdConfig()
        self._last_fire_ms: dict[tuple[str, str], int] = {}
        self._last_seq = 0
        self._distance_m: dict[str, float] = {}
        self._last_position: dict[str, tuple[int, int, float, float]] = {}
        self._seeded_distance = False

    @property
    def config(self) -> ThresholdConfig:
        return self._config

    def last_fire_ms(self, player_id: str, metric: str) -> int | None:
        if metric not in ("speed_kmh", "distance_km"):
            raise ValueError(f"unknown threshold metric {metric!r}")
        return self._last_fire_ms.get((player_id, metric))

    def restore(
        self,
        last_fire_ms: Mapping[tuple[str, str], int] | None = None,
    ) -> None:
        """Rebuild the running distance and cooldowns for a restarted runner.

        Distance is reconstructed from the service's already-ingested frames. Cooldowns
        come from the snapshots the previous process stored: a threshold snapshot is
        the durable record that a fire happened, since the notice itself has no store
        kind or contract schema.
        """
        restored: dict[tuple[str, str], int] = {}
        if last_fire_ms is not None:
            for key, value in last_fire_ms.items():
                if (
                    not isinstance(key, tuple)
                    or len(key) != 2
                    or not isinstance(key[0], str)
                    or not key[0]
                    or key[1] not in ("speed_kmh", "distance_km")
                ):
                    raise ValueError(f"invalid threshold cooldown key {key!r}")
                if (
                    not isinstance(value, int)
                    or isinstance(value, bool)
                    or value < 0
                ):
                    raise ValueError(
                        f"invalid threshold cooldown time for {key[0]} {key[1]}"
                    )
                restored[key] = value
        self._seed_distance(len(self._service.events) + 1)
        self._seeded_distance = True
        # Leave the last stored event eligible for one recovery replay. The runner
        # calls on_frame for it after restore; cooldowns from stored snapshots suppress
        # a fire that was already published, while a fire whose snapshot was lost is
        # rebuilt.
        self._last_seq = max(0, len(self._service.events) - 1)
        self._last_fire_ms = restored

    def on_frame(self, event: Mapping[str, Any]) -> list[ThresholdFire]:
        """Return the threshold fires caused by one tracking frame, in payload order."""
        if not isinstance(event, Mapping):
            raise ValueError("event must be a mapping")
        if event.get("type") != "tracking_frame":
            return []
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
        if seq < self._last_seq:
            raise ValueError(
                f"tracking frame seq {seq} arrived after seq {self._last_seq}"
            )
        if seq == self._last_seq:
            return []
        if match_time_ms == 0:
            self._last_seq = seq
            return []
        payload = event.get("payload")
        players = payload.get("players") if isinstance(payload, Mapping) else None
        if not isinstance(players, list):
            raise ValueError("tracking frame players must be a list")

        replayed_ids: list[str] = []
        if not self._seeded_distance:
            self._seed_distance(seq)
            self._seeded_distance = True
        elif seq > self._last_seq + 1:
            # A replay/old first frame can leave a gap before the live frame. The
            # service already holds the intermediate frames; replay them so the
            # running distance is not undercounted.
            replayed_ids = self._replay_distance_gap(seq)
        self._update_distance(event)

        start_fires = dict(self._last_fire_ms)
        fires: list[ThresholdFire] = []
        try:
            live_ids: set[str] = set()
            distance_checked: set[str] = set()
            for entry in players:
                if not isinstance(entry, Mapping):
                    raise ValueError("tracking frame player must be an object")
                player_id = entry.get("player_id")
                speed_kmh = entry.get("speed_kmh")
                if not isinstance(player_id, str) or not player_id:
                    raise ValueError(
                        "tracking frame player_id must be a non-empty string"
                    )
                if (
                    not isinstance(speed_kmh, (int, float))
                    or isinstance(speed_kmh, bool)
                    or not math.isfinite(speed_kmh)
                ):
                    raise ValueError(
                        "tracking frame speed_kmh must be a finite number"
                    )
                live_ids.add(player_id)

                if speed_kmh >= self._config.speed_kmh:
                    fire = self._fire(
                        seq,
                        match_time_ms,
                        player_id,
                        notice_metric="speed_kmh",
                        snapshot_metric="top_speed_kmh",
                        window={
                            "from_ms": match_time_ms - 1,
                            "to_ms": match_time_ms,
                        },
                        threshold=self._config.speed_kmh,
                    )
                    if fire is not None:
                        fires.append(fire)

                if player_id in distance_checked:
                    continue
                distance_checked.add(player_id)
                fire = self._maybe_distance_fire(seq, match_time_ms, player_id)
                if fire is not None:
                    fires.append(fire)

            # A player can cross the distance threshold in a replayed frame and then
            # be substituted off before the live frame. The live payload no longer
            # contains them, but the service still publishes their cumulative
            # distance, so evaluate those players after the live entries.
            for player_id in replayed_ids:
                if player_id in live_ids or player_id in distance_checked:
                    continue
                fire = self._maybe_distance_fire(seq, match_time_ms, player_id)
                if fire is not None:
                    fires.append(fire)
        except Exception:
            # A frame is all-or-nothing: if a later player fails, earlier cooldowns
            # must not suppress their notices when the caller retries the frame.
            self._last_fire_ms = start_fires
            raise
        self._last_seq = seq
        return fires

    def _seed_distance(self, upto_seq: int) -> None:
        """Catch the running distance up to the first frame this detector sees."""
        for event in self._service.events[: upto_seq - 1]:
            if event.get("type") == "tracking_frame":
                self._update_distance(event)

    def _replay_distance_gap(self, upto_seq: int) -> list[str]:
        """Replay frames between the last delivered frame and ``upto_seq``.

        Returns the player ids seen in those frames, in first-seen order, so the
        caller can still evaluate a player who left the live payload.
        """
        seen: list[str] = []
        seen_set: set[str] = set()
        for event in self._service.events[self._last_seq : upto_seq - 1]:
            if event.get("type") != "tracking_frame":
                continue
            self._update_distance(event)
            for entry in event["payload"]["players"]:
                player_id = entry["player_id"]
                if player_id not in seen_set:
                    seen_set.add(player_id)
                    seen.append(player_id)
        return seen

    def _update_distance(self, event: Mapping[str, Any]) -> None:
        seq = event["seq"]
        match_time_ms = event["match_time_ms"]
        max_gap_ms = (
            stats_ref.FRAME_GAP_FACTOR * 1000.0 / self._service.tracking_hz
        )
        for entry in event["payload"]["players"]:
            player_id = entry["player_id"]
            x, y = float(entry["x"]), float(entry["y"])
            last = self._last_position.get(player_id)
            if last is not None:
                last_seq, last_time, last_x, last_y = last
                if seq <= last_seq:
                    # Idempotent under retries and gap replays: never apply a frame
                    # that has already been folded into the running sum.
                    continue
                if match_time_ms - last_time <= max_gap_ms:
                    self._distance_m[player_id] = self._distance_m.get(
                        player_id, 0.0
                    ) + math.hypot(x - last_x, y - last_y)
            self._last_position[player_id] = (seq, match_time_ms, x, y)

    def _maybe_distance_fire(
        self, seq: int, match_time_ms: int, player_id: str
    ) -> ThresholdFire | None:
        # The running sum mirrors stats_ref's linked-frame distance only to decide
        # when to ask the service; the emitted value always comes back from stats_ref
        # through recompute/snapshot. Compare the same 4 dp value stats_ref publishes,
        # so a threshold crossing at the rounding boundary is not missed.
        estimate_km = round(
            self._distance_m.get(player_id, 0.0) / 1000.0,
            stats_ref.ROUND_DP,
        )
        if estimate_km < self._config.distance_km:
            return None
        key = (player_id, "distance_km")
        last = self._last_fire_ms.get(key)
        if last is not None and match_time_ms - last < self._config.cooldown_ms:
            return None
        distance = self._service.recompute(
            {"entity_type": "player", "entity_id": player_id},
            "distance_km",
            {"from_ms": 0, "to_ms": match_time_ms},
            seq,
            match_id=self._service.match_id,
        )["value"]
        if distance is None or distance < self._config.distance_km:
            return None
        return self._fire(
            seq,
            match_time_ms,
            player_id,
            notice_metric="distance_km",
            snapshot_metric="distance_km",
            window={"from_ms": 0, "to_ms": match_time_ms},
            threshold=self._config.distance_km,
        )

    def _fire(
        self,
        seq: int,
        match_time_ms: int,
        player_id: str,
        *,
        notice_metric: str,
        snapshot_metric: str,
        window: Mapping[str, int],
        threshold: float,
    ) -> ThresholdFire | None:
        key = (player_id, notice_metric)
        last = self._last_fire_ms.get(key)
        if last is not None and match_time_ms - last < self._config.cooldown_ms:
            return None

        snapshot = self._service.snapshot(
            self._service.match_id,
            seq,
            window,
            [
                {
                    "subject": {"entity_type": "player", "entity_id": player_id},
                    "metrics": [snapshot_metric],
                }
            ],
        )
        entities = snapshot["entities"]
        if not entities:
            return None
        observed = entities[0]["metrics"].get(snapshot_metric)
        if observed is None or observed < threshold:
            return None

        notice = {
            "type": "threshold",
            "match_id": self._service.match_id,
            "seq": seq,
            "match_time_ms": match_time_ms,
            "player_id": player_id,
            "metric": notice_metric,
            "snapshot_metric": snapshot_metric,
            "threshold": threshold,
            "observed": observed,
            "snapshot_id": snapshot["snapshot_id"],
        }
        self._last_fire_ms[key] = match_time_ms
        return ThresholdFire(snapshot=snapshot, notice=notice)
