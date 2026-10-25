"""Event-bus runner for the stats engine (task 6).

The runner is deliberately thin: it validates each event, feeds the library components
in a deterministic order, and publishes only documents those components built. It owns
no formulas. A restart reloads the append-only Store, seeds the snapshot ids and
cooldowns, and resumes from the consumer group's committed offset.

Threshold notices have no contract schema or bus topic (see ``.agent/QUESTIONS.md``),
so they travel on the ``snapshots`` topic immediately after the snapshot they cite.
The runner validates their internal shape before publishing them.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import validate as contracts

from receipts_common.bus import EventBus, LocalEventBus
from receipts_common.io import ValidatingWriter, validate_document
from receipts_common.store import DocumentStore, MemoryStore

from .service import StatsDocumentError, StatsService
from .standing import (
    REFRESH_INTERVAL_MS,
    ROLLING_WINDOW_MS,
    STANDING_TEAM_METRICS,
    StandingScheduler,
    ThresholdConfig,
    ThresholdDetector,
)
from .state import (
    MATCH_STATE_MATCH_METRICS,
    MATCH_STATE_TEAM_METRICS,
    MatchStateBuilder,
)

_NOTICE_KEYS = frozenset(
    {
        "type",
        "match_id",
        "seq",
        "match_time_ms",
        "player_id",
        "metric",
        "snapshot_metric",
        "threshold",
        "observed",
        "snapshot_id",
    }
)
_THRESHOLD_METRICS = {
    "speed_kmh": "top_speed_kmh",
    "distance_km": "distance_km",
}


class StatsRunnerError(RuntimeError):
    """The runner cannot preserve its event or document ordering contract."""


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _finite_number(value: Any, name: str) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise StatsRunnerError(f"threshold notice {name} must be a finite number")
    return float(value)


@dataclass(frozen=True, slots=True)
class _Pending:
    topic: str
    key: str
    doc: dict[str, Any]
    store_kind: str | None = None


class StatsRunner:
    """Consume one match's ``events`` and publish snapshots and match state.

    The runner is single-match and single-threaded by design. Multiple matches need
    multiple runner instances; the bus key is the match id. Threshold notices are
    opt-in: pass ``threshold_config`` to publish them. ``run_local`` enables the
    task-4 defaults for the demo path.
    """

    def __init__(
        self,
        bus: EventBus,
        store: DocumentStore,
        *,
        group: str = "stats",
        match_id: str | None = None,
        threshold_config: ThresholdConfig | Mapping[str, Any] | None = None,
        rolling_window_ms: int = ROLLING_WINDOW_MS,
        refresh_interval_ms: int = REFRESH_INTERVAL_MS,
        from_offset: int = 0,
    ) -> None:
        if not isinstance(group, str) or not group:
            raise ValueError("consumer group must be a non-empty string")
        self._bus = bus
        self._store = store
        self._writer = ValidatingWriter()

        stored_events = store.list_documents("events", match_id)
        stored_events = sorted(stored_events, key=lambda event: event.get("seq", -1))
        if match_id is None:
            matches = {event.get("match_id") for event in stored_events}
            matches.discard(None)
            if len(matches) > 1:
                raise StatsRunnerError(
                    "store contains events for several matches; pass match_id"
                )
            if matches:
                match_id = next(iter(matches))
        for expected, event in enumerate(stored_events, start=1):
            if event.get("seq") != expected:
                raise StatsRunnerError(
                    "stored event stream is not gapless from seq 1: "
                    f"position {expected} has seq {event.get('seq')!r}"
                )

        self._service = StatsService(
            stored_events if stored_events else None,
            match_id=match_id,
            store=store,
        )
        if self._service.events:
            match_id = self._service.match_id
        self._match_id = match_id
        self._stored_events: dict[str, dict[str, Any]] = {}
        for event in stored_events:
            event_id = event.get("event_id")
            if event_id in self._stored_events:
                raise StatsRunnerError(f"duplicate stored event id {event_id!r}")
            self._stored_events[event_id] = event

        stored_snapshots = (
            store.list_documents("snapshots", self._match_id)
            if self._match_id is not None
            else []
        )
        if stored_snapshots:
            if not self._service.events:
                raise StatsRunnerError(
                    "store has snapshots but no event stream to validate them against"
                )
            self._service.restore_snapshots(stored_snapshots)
        self._stored_snapshots: dict[str, dict[str, Any]] = {}
        for snapshot in stored_snapshots:
            self._stored_snapshots[snapshot["snapshot_id"]] = snapshot

        stored_states = (
            store.list_documents("matchstate", self._match_id)
            if self._match_id is not None
            else []
        )
        self._stored_states: dict[int, dict[str, Any]] = {}
        for state in stored_states:
            validate_document("matchstate", state)
            self._stored_states[state["as_of_seq"]] = state
        self._stored_state_seqs = set(self._stored_states)
        if stored_states:
            if not self._service.events:
                raise StatsRunnerError(
                    "store has match state but no event stream to validate it against"
                )
            claims = store.list_documents("claims", self._match_id)
            verdicts = store.list_documents("verdicts", self._match_id)
            for state in stored_states:
                errors = contracts.check_match_state(
                    state,
                    self._service.events,
                    claims,
                    verdicts,
                    stored_snapshots,
                )
                if errors:
                    raise StatsDocumentError(
                        "stored match state is invalid: " + "; ".join(errors[:5])
                    )

        (
            standing_start,
            standing_refresh_seq,
            standing_refresh_ms,
        ) = self._standing_seed(stored_snapshots, rolling_window_ms)
        self._scheduler = StandingScheduler(
            self._service,
            rolling_window_ms=rolling_window_ms,
            refresh_interval_ms=refresh_interval_ms,
            start_after_seq=standing_start,
            last_refresh_seq=standing_refresh_seq,
            last_refresh_ms=standing_refresh_ms,
        )

        self._thresholds_enabled = threshold_config is not None
        if threshold_config is None:
            config = ThresholdConfig()
        elif isinstance(threshold_config, ThresholdConfig):
            config = threshold_config
        elif isinstance(threshold_config, Mapping):
            config = ThresholdConfig.from_mapping(threshold_config)
        else:
            raise TypeError("threshold_config must be a ThresholdConfig or mapping")
        self._detector = ThresholdDetector(self._service, config)
        self._detector.restore(self._threshold_cooldowns(stored_snapshots))
        self._builder = MatchStateBuilder(self._service, store)

        self._subscription = bus.subscribe("events", group, from_offset=from_offset)
        self._outbox: list[_Pending] = []
        self._pending_snapshot_ids: set[str] = set()
        self._pending_state_seqs: set[int] = set()
        self._pending_notice_keys: set[tuple[str, str]] = set()
        self._recovery_pending = True
        self._failed: str | None = None
        self._processed_records = 0
        self._published_snapshots = 0
        self._published_states = 0
        self._threshold_notices = 0

    # ------------------------------------------------------------------ properties
    @property
    def service(self) -> StatsService:
        return self._service

    @property
    def scheduler(self) -> StandingScheduler:
        return self._scheduler

    @property
    def detector(self) -> ThresholdDetector:
        return self._detector

    @property
    def match_id(self) -> str | None:
        return self._match_id

    @property
    def last_processed_seq(self) -> int:
        return len(self._service.events)

    @property
    def processed_records(self) -> int:
        return self._processed_records

    @property
    def published_snapshots(self) -> int:
        return self._published_snapshots

    @property
    def published_states(self) -> int:
        return self._published_states

    @property
    def threshold_notices(self) -> int:
        return self._threshold_notices

    # ------------------------------------------------------------------ consuming
    def run_once(self, timeout: float | None = 0.0) -> bool:
        """Process at most one bus record. Return False when the poll timed out."""
        self._ensure_recovered()
        self._flush_outbox()
        record = self._subscription.poll(timeout)
        if record is None:
            return False
        self._process_record(record)
        return True

    def run_until_idle(self, timeout: float | None = 0.0) -> int:
        """Drain records until a poll returns None; return the number processed."""
        count = 0
        while self.run_once(timeout):
            count += 1
        return count

    def flush(self) -> None:
        """Retry pending publications without polling for a new event."""
        self._ensure_recovered()
        self._flush_outbox()

    # ------------------------------------------------------------------ recovery
    def _ensure_recovered(self) -> None:
        if not self._recovery_pending:
            return
        self._catch_up_standing()
        self._recover_thresholds()
        self._recover_match_states()
        self._reconcile_bus()
        self._flush_outbox()
        self._recovery_pending = False

    def _catch_up_standing(self) -> None:
        """Emit any standing snapshots whose events were stored before a crash."""
        if not self._service.events:
            return
        for snapshot in self._scheduler.on_event(self._service.events[-1]):
            self._enqueue_snapshot(snapshot)

    def _recover_thresholds(self) -> None:
        """Replay the last stored event through the detector once on startup.

        ``ThresholdDetector.restore`` leaves the last event eligible. A fire whose
        snapshot was already stored is suppressed by its restored cooldown; a fire
        whose snapshot was lost is rebuilt and published. A stored snapshot whose
        notice was lost is reconstructed by ``_reconcile_bus``.
        """
        if not self._thresholds_enabled or not self._service.events:
            return
        for fire in self._detector.on_frame(self._service.events[-1]):
            self._enqueue_snapshot(fire.snapshot)
            self._enqueue_notice(fire.notice)

    def _recover_match_states(self) -> None:
        """Build states for boundary events that have no stored state yet."""
        if not self._service.events:
            return
        last_stored = max(self._stored_state_seqs, default=0)
        for event in self._service.events:
            if event["seq"] <= last_stored:
                continue
            if event["type"] not in ("period_start", "period_end"):
                continue
            if event["match_time_ms"] <= 0:
                continue
            self._enqueue_state(self._builder.build(event["seq"]))

    def _standing_seed(
        self,
        snapshots: Sequence[Mapping[str, Any]],
        rolling_window_ms: int,
    ) -> tuple[int, int | None, int | None]:
        if not self._service.events or not self._service.teams:
            return 0, None, None
        team_ids = set(self._service.teams)
        standing_metrics = set(STANDING_TEAM_METRICS)
        latest_seq: int | None = None
        latest_windows: set[int] = set()
        for snapshot in snapshots:
            entities = snapshot.get("entities")
            if not isinstance(entities, list) or len(entities) != len(team_ids):
                continue
            if not all(
                isinstance(entity, Mapping)
                and isinstance(entity.get("subject"), Mapping)
                and entity["subject"].get("entity_type") == "team"
                and entity["subject"].get("entity_id") in team_ids
                and isinstance(entity.get("metrics"), Mapping)
                for entity in entities
            ):
                continue
            if {entity["subject"]["entity_id"] for entity in entities} != team_ids:
                continue
            metrics = set().union(*(entity["metrics"].keys() for entity in entities))
            if not metrics or not metrics <= standing_metrics:
                continue
            seq = snapshot["as_of_seq"]
            if latest_seq is None or seq > latest_seq:
                latest_seq = seq
                latest_windows = {snapshot["window"]["from_ms"]}
            elif seq == latest_seq:
                latest_windows.add(snapshot["window"]["from_ms"])
        if latest_seq is None:
            return 0, None, None
        latest_ms = self._service.match_time_ms(latest_seq)
        expected_windows = 2 if latest_ms > rolling_window_ms else 1
        if len(latest_windows) < expected_windows:
            # One sibling is missing (for example the rolling snapshot was stored
            # before the whole-match sibling failed). Replay the latest event with no
            # last-refresh time so the scheduler rebuilds both windows; the cache
            # returns the stored sibling and only the missing one is new.
            return max(0, latest_seq - 1), None, None
        return latest_seq, latest_seq, latest_ms

    def _threshold_cooldowns(
        self, snapshots: Sequence[Mapping[str, Any]]
    ) -> dict[tuple[str, str], int]:
        cooldowns: dict[tuple[str, str], int] = {}
        for snapshot in snapshots:
            entities = snapshot.get("entities")
            if not isinstance(entities, list) or len(entities) != 1:
                continue
            entity = entities[0]
            subject = entity.get("subject") if isinstance(entity, Mapping) else None
            metrics = entity.get("metrics") if isinstance(entity, Mapping) else None
            if (
                not isinstance(subject, Mapping)
                or subject.get("entity_type") != "player"
                or not isinstance(subject.get("entity_id"), str)
                or not isinstance(metrics, Mapping)
                or not metrics
                or not set(metrics) <= {"top_speed_kmh", "distance_km"}
            ):
                continue
            match_time_ms = snapshot["window"]["to_ms"]
            player_id = subject["entity_id"]
            if "top_speed_kmh" in metrics:
                key = (player_id, "speed_kmh")
                cooldowns[key] = max(cooldowns.get(key, -1), match_time_ms)
            if "distance_km" in metrics:
                key = (player_id, "distance_km")
                cooldowns[key] = max(cooldowns.get(key, -1), match_time_ms)
        return cooldowns

    def _bus_records(self, topic: str) -> list[dict[str, Any]] | None:
        records = getattr(self._bus, "records", None)
        if not callable(records):
            return None
        return [record.doc for record in records(topic)]

    def _is_threshold_snapshot(self, snapshot: Mapping[str, Any]) -> bool:
        entities = snapshot.get("entities")
        if not isinstance(entities, list) or len(entities) != 1:
            return False
        entity = entities[0]
        subject = entity.get("subject") if isinstance(entity, Mapping) else None
        metrics = entity.get("metrics") if isinstance(entity, Mapping) else None
        return (
            isinstance(subject, Mapping)
            and subject.get("entity_type") == "player"
            and isinstance(subject.get("entity_id"), str)
            and isinstance(metrics, Mapping)
            and bool(metrics)
            and set(metrics) <= {"top_speed_kmh", "distance_km"}
        )

    def _notices_from_snapshot(
        self, snapshot: Mapping[str, Any]
    ) -> list[dict[str, Any]]:
        if not self._is_threshold_snapshot(snapshot):
            return []
        entity = snapshot["entities"][0]
        metrics = entity["metrics"]
        notices: list[dict[str, Any]] = []
        for metric in ("speed_kmh", "distance_km"):
            snapshot_metric = _THRESHOLD_METRICS[metric]
            if snapshot_metric not in metrics:
                continue
            notices.append(
                {
                    "type": "threshold",
                    "match_id": snapshot["match_id"],
                    "seq": snapshot["as_of_seq"],
                    "match_time_ms": snapshot["window"]["to_ms"],
                    "player_id": entity["subject"]["entity_id"],
                    "metric": metric,
                    "snapshot_metric": snapshot_metric,
                    "threshold": getattr(self._detector.config, metric),
                    "observed": metrics[snapshot_metric],
                    "snapshot_id": snapshot["snapshot_id"],
                }
            )
        return notices

    def _reconcile_bus(self) -> None:
        """Republish stored documents that the bus did not confirm before a crash.

        The local bus exposes its append-only log, so recovery can compare the Store
        with what consumers actually received. A bus implementation without a
        readable log cannot make this distinction; it keeps at-least-once semantics
        and the runner does not guess.
        """
        snapshot_documents = self._bus_records("snapshots")
        if snapshot_documents is None:
            return
        existing_snapshot_ids = {
            document["snapshot_id"]
            for document in snapshot_documents
            if isinstance(document, Mapping)
            and document.get("type") != "threshold"
            and isinstance(document.get("snapshot_id"), str)
        }
        existing_notice_ids = {
            document["snapshot_id"]
            for document in snapshot_documents
            if isinstance(document, Mapping)
            and document.get("type") == "threshold"
            and isinstance(document.get("snapshot_id"), str)
        }
        for snapshot in self._stored_snapshots.values():
            if snapshot["snapshot_id"] not in existing_snapshot_ids:
                self._enqueue_snapshot(snapshot, republish=True)

        state_documents = self._bus_records("matchstate")
        if state_documents is not None:
            existing_states = {
                (document.get("match_id"), document.get("as_of_seq"))
                for document in state_documents
                if isinstance(document, Mapping)
            }
            for state in self._stored_states.values():
                if (state["match_id"], state["as_of_seq"]) not in existing_states:
                    self._enqueue_state(state, republish=True)

        if not self._thresholds_enabled:
            return
        for snapshot in self._stored_snapshots.values():
            for notice in self._notices_from_snapshot(snapshot):
                if notice["snapshot_id"] in existing_notice_ids:
                    continue
                self._validate_threshold_notice(notice)
                self._enqueue_notice(notice)

    # ------------------------------------------------------------------ processing
    def _process_record(self, record: Any) -> None:
        if getattr(record, "topic", None) != "events":
            raise StatsRunnerError(
                f"runner subscribed to events but received {getattr(record, 'topic', None)!r}"
            )
        if self._match_id is not None and record.key != self._match_id:
            # A topic subscription carries every match. Each runner owns one key;
            # committing the skipped offset keeps the consumer group moving without
            # feeding another match's event into this service.
            self._subscription.commit(record.offset)
            return
        document = getattr(record, "doc", None)
        if not isinstance(document, dict):
            raise StatsRunnerError("bus event is not an object")
        validate_document("events", document)
        if record.key != document.get("match_id"):
            raise StatsRunnerError(
                "bus record key does not match the event's match_id"
            )
        self._process_event(document)
        if self._match_id is None:
            self._match_id = self._service.match_id
        self._subscription.commit(record.offset)
        self._processed_records += 1

    def _process_event(self, event: dict[str, Any]) -> None:
        if self._failed is not None:
            raise StatsRunnerError(self._failed)
        seq = event.get("seq")
        if not _is_int(seq) or seq < 1:
            raise StatsRunnerError("event seq must be a positive integer")
        last = len(self._service.events)
        if seq <= last:
            actual = self._service.events[seq - 1]
            if actual != event:
                raise StatsRunnerError(
                    f"event seq {seq} differs from the already-ingested event"
                )
            if self._match_id is None:
                self._match_id = self._service.match_id
            self._ensure_event_stored(event)
            self._flush_outbox()
            return
        if seq != last + 1:
            raise StatsRunnerError(
                f"event seq {seq} is not the next event after seq {last}"
            )

        self._service.add_event(event)
        if self._match_id is None:
            self._match_id = self._service.match_id
        try:
            fires = (
                self._detector.on_frame(event) if self._thresholds_enabled else []
            )
            standing = self._scheduler.on_event(event)
            state = self._builder.on_event(event)
            self._ensure_event_stored(event)
        except Exception as exc:
            self._failed = (
                f"event seq {seq} was ingested but its documents could not be built; "
                "restart the runner so the event is replayed from the bus: "
                f"{exc}"
            )
            raise

        for fire in fires:
            self._enqueue_snapshot(fire.snapshot)
            self._enqueue_notice(fire.notice)
        for snapshot in standing:
            self._enqueue_snapshot(snapshot)
        if state is not None:
            self._enqueue_state(state)
        self._flush_outbox()

    def _ensure_event_stored(self, event: Mapping[str, Any]) -> None:
        event_id = event.get("event_id")
        if not isinstance(event_id, str) or not event_id:
            raise StatsRunnerError("event has no event_id")
        existing = self._stored_events.get(event_id)
        if existing is not None:
            if existing != event:
                raise StatsRunnerError(
                    f"event id {event_id} is already stored with different content"
                )
            return
        self._writer.append(self._store, "events", dict(event))
        self._stored_events[event_id] = copy.deepcopy(dict(event))

    # ------------------------------------------------------------------ outbox
    def _enqueue_snapshot(
        self, snapshot: Mapping[str, Any], *, republish: bool = False
    ) -> None:
        snapshot_id = snapshot.get("snapshot_id")
        if snapshot_id in self._pending_snapshot_ids:
            return
        if not republish and snapshot_id in self._stored_snapshots:
            return
        validate_document("snapshots", dict(snapshot))
        document = dict(snapshot)
        self._outbox.append(
            _Pending("snapshots", document["match_id"], document, "snapshots")
        )
        self._pending_snapshot_ids.add(snapshot_id)

    def _enqueue_state(
        self, state: Mapping[str, Any], *, republish: bool = False
    ) -> None:
        seq = state["as_of_seq"]
        if seq in self._pending_state_seqs:
            return
        if not republish and seq in self._stored_state_seqs:
            return
        # The state document only cites the whole-match snapshot by id; downstream
        # readers need that snapshot on the bus too. The builder just created it, so
        # the service cache returns the same document without allocating another id.
        snapshot = self._whole_match_snapshot(state)
        self._enqueue_snapshot(snapshot)
        validate_document("matchstate", dict(state))
        document = dict(state)
        self._outbox.append(
            _Pending("matchstate", document["match_id"], document, "matchstate")
        )
        self._pending_state_seqs.add(seq)

    def _whole_match_snapshot(self, state: Mapping[str, Any]) -> dict[str, Any]:
        stored = self._stored_snapshots.get(state["snapshot_id"])
        if stored is not None:
            # A restored state may cite a snapshot whose emitted metrics omit an
            # undefined metric (ppda for one team). Rebuilding the request from the
            # document would not reproduce that omission, so reuse the stored copy.
            return stored
        match_id = state["match_id"]
        as_of_seq = state["as_of_seq"]
        now = self._service.match_time_ms(as_of_seq)
        requests = [
            {
                "subject": {"entity_type": "team", "entity_id": team_id},
                "metrics": list(MATCH_STATE_TEAM_METRICS),
            }
            for team_id in self._service.teams
        ]
        requests.append(
            {
                "subject": {"entity_type": "match", "entity_id": match_id},
                "metrics": list(MATCH_STATE_MATCH_METRICS),
            }
        )
        snapshot = self._service.snapshot(
            match_id,
            as_of_seq,
            {"from_ms": 0, "to_ms": now},
            requests,
        )
        if snapshot["snapshot_id"] != state["snapshot_id"]:
            raise StatsRunnerError(
                "match state cites a different whole-match snapshot than the service cache"
            )
        return snapshot

    def _enqueue_notice(self, notice: Mapping[str, Any]) -> None:
        # The cited snapshot is queued first; validation needs it in the stored map,
        # so it runs when the outbox reaches the notice.
        key = (str(notice.get("snapshot_id")), str(notice.get("metric")))
        if key in self._pending_notice_keys:
            return
        self._outbox.append(_Pending("snapshots", notice["match_id"], dict(notice)))
        self._pending_notice_keys.add(key)

    def _flush_outbox(self) -> None:
        while self._outbox:
            item = self._outbox[0]
            if item.store_kind == "snapshots":
                snapshot_id = item.doc["snapshot_id"]
                if snapshot_id not in self._stored_snapshots:
                    self._writer.append(self._store, "snapshots", item.doc)
                    self._stored_snapshots[snapshot_id] = copy.deepcopy(item.doc)
                self._writer.publish(self._bus, item.topic, item.key, item.doc)
                self._pending_snapshot_ids.discard(snapshot_id)
                self._published_snapshots += 1
            elif item.store_kind == "matchstate":
                seq = item.doc["as_of_seq"]
                if seq not in self._stored_state_seqs:
                    self._writer.append(self._store, "matchstate", item.doc)
                    self._stored_state_seqs.add(seq)
                self._writer.publish(self._bus, item.topic, item.key, item.doc)
                self._pending_state_seqs.discard(seq)
                self._published_states += 1
            else:
                self._validate_threshold_notice(item.doc)
                self._bus.publish(item.topic, item.key, item.doc)
                self._pending_notice_keys.discard(
                    (item.doc["snapshot_id"], item.doc["metric"])
                )
                self._threshold_notices += 1
            self._outbox.pop(0)

    def _validate_threshold_notice(self, notice: Mapping[str, Any]) -> None:
        if not isinstance(notice, Mapping) or set(notice) != _NOTICE_KEYS:
            raise StatsRunnerError("threshold notice has the wrong shape")
        if notice.get("type") != "threshold":
            raise StatsRunnerError("threshold notice type must be 'threshold'")
        if self._match_id is not None and notice.get("match_id") != self._match_id:
            raise StatsRunnerError("threshold notice match_id differs from the runner")
        if not _is_int(notice.get("seq")) or notice["seq"] < 1:
            raise StatsRunnerError("threshold notice seq must be a positive integer")
        if not _is_int(notice.get("match_time_ms")) or notice["match_time_ms"] < 0:
            raise StatsRunnerError("threshold notice match_time_ms is invalid")
        player_id = notice.get("player_id")
        if not isinstance(player_id, str) or not player_id:
            raise StatsRunnerError("threshold notice player_id is invalid")
        metric = notice.get("metric")
        snapshot_metric = notice.get("snapshot_metric")
        if _THRESHOLD_METRICS.get(metric) != snapshot_metric:
            raise StatsRunnerError("threshold notice metric pair is invalid")
        threshold = _finite_number(notice.get("threshold"), "threshold")
        observed = _finite_number(notice.get("observed"), "observed")
        if threshold <= 0 or observed < threshold:
            raise StatsRunnerError("threshold notice values are inconsistent")
        snapshot_id = notice.get("snapshot_id")
        snapshot = self._stored_snapshots.get(snapshot_id)
        if snapshot is None:
            raise StatsRunnerError(
                "threshold notice cites a snapshot that has not been stored"
            )
        if notice["seq"] != snapshot["as_of_seq"]:
            raise StatsRunnerError(
                "threshold notice seq does not match the cited snapshot"
            )
        if notice["match_time_ms"] != snapshot["window"]["to_ms"]:
            raise StatsRunnerError(
                "threshold notice match_time_ms does not match the cited snapshot"
            )
        if notice["match_id"] != snapshot["match_id"]:
            raise StatsRunnerError(
                "threshold notice match_id does not match the cited snapshot"
            )
        configured = (
            self._detector.config.speed_kmh
            if metric == "speed_kmh"
            else self._detector.config.distance_km
        )
        if threshold != configured:
            raise StatsRunnerError(
                "threshold notice threshold does not match the runner configuration"
            )
        entities = snapshot.get("entities", [])
        if len(entities) != 1:
            raise StatsRunnerError("threshold snapshot must contain one entity")
        entity = entities[0]
        if (
            entity.get("subject")
            != {"entity_type": "player", "entity_id": player_id}
            or entity.get("metrics", {}).get(snapshot_metric) != observed
        ):
            raise StatsRunnerError(
                "threshold notice does not match the snapshot it cites"
            )


def run_local(
    events: Sequence[Mapping[str, Any]],
    *,
    bus: EventBus | None = None,
    store: DocumentStore | None = None,
    group: str = "stats-local",
    **runner_kwargs: Any,
) -> StatsRunner:
    """Publish a local event list and drain it through a runner.

    This is the in-process path used by tests and the demo: no network, no pacing, and
    the same validated documents the bus path produces.
    """
    bus = LocalEventBus() if bus is None else bus
    store = MemoryStore() if store is None else store
    # The demo path enables the task-4 defaults; a raw runner only publishes notices
    # when its caller explicitly configures them.
    runner_kwargs.setdefault("threshold_config", ThresholdConfig())
    writer = ValidatingWriter()
    for event in events:
        if not isinstance(event, Mapping):
            raise StatsRunnerError("local event is not an object")
        writer.publish(bus, "events", event["match_id"], dict(event))
    runner = StatsRunner(bus, store, group=group, **runner_kwargs)
    runner.run_until_idle(timeout=0)
    return runner
