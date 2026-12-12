"""StatsService: validated snapshots and exact recomputation on top of ``stats_ref``.

The service is a thin, deterministic wrapper. It never reimplements a formula: every value
comes from ``stats_ref.StatsContext.metric``. Requests are validated before any work, every
emitted document is validated against the frozen snapshot contract, and a ``StatsContext``
is cached per ``as_of_seq`` so repeated and standing requests stay cheap.
"""

from __future__ import annotations

import copy
import math
import threading
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import stats_ref
import validate as contracts

from receipts_common.ids import IdAllocator

from .cache import SnapshotCache, snapshot_key
from .stream import (
    StreamValidationError,
    ensure_finite,
    validate_event_document,
    validate_stream,
)
from .version import EXPECTED_STATS_ENGINE_VERSION, check_stats_engine_version

if TYPE_CHECKING:
    from receipts_common.store import DocumentStore

SCHEMA_VERSION = "1.0.0"
MAX_ENTITIES = 60
MAX_MATCH_TIME_MS = 10_800_000
ENTITY_TYPES = ("player", "team", "match")
_PROBE_SNAPSHOT_ID = "snap_0000001"


class StatsRequestError(ValueError):
    """A request the engine refuses: unknown subject, wrong scope, invalid window."""


class StatsDocumentError(RuntimeError):
    """An internally built document failed its own contract. Always a bug, never repaired."""


@dataclass(frozen=True, slots=True)
class _EntityRequest:
    entity_type: str
    entity_id: str
    metrics: tuple[str, ...]

    @property
    def subject(self) -> dict[str, str]:
        return {"entity_type": self.entity_type, "entity_id": self.entity_id}


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


class StatsService:
    """One service instance holds one match's events and its snapshot id sequence."""

    def __init__(
        self,
        events: Sequence[Mapping[str, Any]] | None = None,
        *,
        match_id: str | None = None,
        expected_stats_engine_version: str = EXPECTED_STATS_ENGINE_VERSION,
        context_cache_size: int = 8,
        validate: bool = True,
        store: DocumentStore | None = None,
    ) -> None:
        if not _is_int(context_cache_size) or context_cache_size < 1:
            raise ValueError("context_cache_size must be a positive integer")
        self._version = check_stats_engine_version(
            stats_ref.STATS_ENGINE_VERSION, expected_stats_engine_version
        )
        self._context_cache_size = context_cache_size
        self._contexts: OrderedDict[int, stats_ref.StatsContext] = OrderedDict()
        self._lock = threading.RLock()
        self._ids = IdAllocator()
        self._snapshots = SnapshotCache()
        self._snapshot_id_floor = 0
        self._events: list[dict[str, Any]] = []
        self._match_id: str | None = match_id
        self._teams: tuple[str, ...] = ()
        self._roster: dict[str, str] = {}
        self._tracking_hz: int = 1
        self._store = store
        if events:
            self.extend(events, validate=validate)

    # ------------------------------------------------------------------ ingestion
    def extend(
        self, events: Sequence[Mapping[str, Any]], *, validate: bool = True
    ) -> None:
        """Append events, checking envelope continuity; schema-validates unless trusted."""
        additions = list(events)
        if not additions:
            return
        with self._lock:
            first_seq = len(self._events) + 1
            previous_time = self._events[-1]["match_time_ms"] if self._events else -1
            for offset, event in enumerate(additions):
                if not isinstance(event, Mapping):
                    raise StreamValidationError(
                        f"event at position {first_seq + offset} is not an object"
                    )
                seq = event.get("seq")
                if seq != first_seq + offset:
                    raise StreamValidationError(
                        f"event seq {seq!r}: expected seq {first_seq + offset} "
                        "(gapless, starting at 1)"
                    )
                if event.get("match_id") is None:
                    raise StreamValidationError(f"event seq {seq}: match_id is required")
                if self._match_id is not None and event["match_id"] != self._match_id:
                    raise StreamValidationError(
                        f"event seq {seq}: match_id {event['match_id']!r} "
                        "differs from the stream"
                    )
                match_time = event.get("match_time_ms")
                if not _is_int(match_time) or match_time < previous_time:
                    raise StreamValidationError(
                        f"event seq {seq}: match_time_ms goes backwards or is not an integer"
                    )
                previous_time = match_time
            if not self._events and additions[0].get("type") != "match_metadata":
                raise StreamValidationError("event stream must start with match_metadata")
            candidate = self._events + [dict(event) for event in additions]
            if validate:
                if self._events:
                    for event in additions:
                        validate_event_document(dict(event))
                        ensure_finite(dict(event), f"event seq {event.get('seq')}")
                    errors = contracts.check_event_stream(candidate)
                    if errors:
                        raise StreamValidationError(
                            "invalid event stream: " + "; ".join(errors[:8])
                        )
                else:
                    validate_stream(candidate)
            else:
                # The caller validated the schema; non-finite numbers still fail closed
                # because jsonschema accepts NaN and the snapshot contract does not.
                for event in additions:
                    ensure_finite(dict(event), f"event seq {event.get('seq')}")
            # Parse metadata into locals; commit only after every check has passed, so a
            # rejected append leaves the service exactly as it was.
            match_id, teams, roster, tracking_hz = self._parse_metadata(candidate[0])
            self._events = candidate
            self._match_id = match_id
            self._teams = teams
            self._roster = roster
            self._tracking_hz = tracking_hz

    def add_event(self, event: Mapping[str, Any], *, validated: bool = False) -> None:
        """Append one event. ``validated`` is for callers that already ran the contract."""
        self.extend([event], validate=not validated)

    @staticmethod
    def _parse_metadata(
        event: Mapping[str, Any],
    ) -> tuple[str, tuple[str, ...], dict[str, str], int]:
        """Check the metadata invariants stats_ref relies on, without mutating state."""
        match_id = event.get("match_id")
        if not isinstance(match_id, str) or not match_id:
            raise StreamValidationError("metadata: match_id must be a non-empty string")
        meta = event.get("payload")
        if not isinstance(meta, Mapping):
            raise StreamValidationError("metadata: payload must be an object")
        teams = meta.get("teams")
        if not isinstance(teams, list) or len(teams) != 2:
            raise StreamValidationError("metadata: exactly two teams are required")
        team_ids: list[str] = []
        sides: list[str] = []
        for entry in teams:
            team_id = entry.get("team_id") if isinstance(entry, Mapping) else None
            side = entry.get("side") if isinstance(entry, Mapping) else None
            if not isinstance(team_id, str) or not team_id:
                raise StreamValidationError("metadata: team_id must be a non-empty string")
            if side not in ("home", "away"):
                raise StreamValidationError(
                    "metadata: team side must be exactly 'home' or 'away'"
                )
            team_ids.append(team_id)
            sides.append(side)
        if len(set(team_ids)) != 2:
            raise StreamValidationError("metadata: team ids must be distinct")
        if sides.count("home") != 1 or sides.count("away") != 1:
            raise StreamValidationError(
                "metadata: teams must be exactly one home and one away"
            )
        players = meta.get("players")
        if not isinstance(players, list) or not players:
            raise StreamValidationError("metadata: players must be a non-empty list")
        roster: dict[str, str] = {}
        for entry in players:
            player_id = entry.get("player_id") if isinstance(entry, Mapping) else None
            team_id = entry.get("team_id") if isinstance(entry, Mapping) else None
            if not isinstance(player_id, str) or not player_id:
                raise StreamValidationError("metadata: player_id must be a non-empty string")
            if team_id not in team_ids:
                raise StreamValidationError(
                    f"metadata: player {player_id} is on unknown team {team_id!r}"
                )
            if player_id in roster:
                raise StreamValidationError(
                    f"metadata: duplicate player_id {player_id} in roster"
                )
            roster[player_id] = team_id
        tracking_hz = meta.get("tracking_hz")
        if not _is_int(tracking_hz) or tracking_hz <= 0:
            raise StreamValidationError("metadata: tracking_hz must be a positive integer")
        return match_id, tuple(team_ids), roster, tracking_hz

    # ------------------------------------------------------------------ properties
    @property
    def events(self) -> list[dict[str, Any]]:
        return list(self._events)

    @property
    def match_id(self) -> str:
        if self._match_id is None:
            raise StatsRequestError("the service has no events")
        return self._match_id

    @property
    def stats_engine_version(self) -> str:
        return self._version

    @property
    def teams(self) -> tuple[str, ...]:
        return self._teams

    @property
    def roster(self) -> dict[str, str]:
        return dict(self._roster)

    @property
    def tracking_hz(self) -> int:
        return self._tracking_hz

    @property
    def store(self) -> DocumentStore | None:
        return self._store

    # ------------------------------------------------------------------ public API
    def snapshot(
        self,
        match_id: str,
        as_of_seq: int,
        window: Mapping[str, Any],
        requests: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        """Build and validate one snapshot, or return the cached document for it.

        Identical requests (same match, as-of, window, subjects and metric sets) share
        one id and one document; request order is canonicalised in the key only, so the
        stored document keeps the order of the request that first created it.
        """
        self._check_match(match_id)
        entity_requests = self._normalise_requests(requests)
        normalised_window = self._normalise_window(window, as_of_seq)
        context = self._context(as_of_seq)
        # Cache by the complete request so a cache hit does no metric work at all.
        # Undefined metrics make the emitted document narrower than this key, so a
        # build also registers the emitted key as an alias. That keeps restart
        # recovery stable without paying for a separate metric pre-pass.
        request_key = snapshot_key(
            match_id,
            as_of_seq,
            normalised_window,
            (
                (request.entity_type, request.entity_id, request.metrics)
                for request in entity_requests
            ),
        )

        def build() -> dict[str, Any]:
            entities = self._snapshot_entities(
                as_of_seq, normalised_window, entity_requests, context
            )
            if not entities:
                raise StatsRequestError(
                    "no requested metric is defined for this subject and window; "
                    "nothing to emit"
                )
            emitted_key = snapshot_key(
                match_id,
                as_of_seq,
                normalised_window,
                (
                    (
                        entity["subject"]["entity_type"],
                        entity["subject"]["entity_id"],
                        entity["metrics"],
                    )
                    for entity in entities
                ),
            )
            existing = self._snapshots.get(emitted_key)
            if existing is not None:
                self._snapshots.put_alias(request_key, existing)
                return existing
            document = self._build_snapshot(
                _PROBE_SNAPSHOT_ID, as_of_seq, normalised_window, entities
            )
            errors = contracts.validate_snapshot(document)
            if errors:
                raise StatsDocumentError(
                    "stats engine built an invalid snapshot: " + "; ".join(errors[:5])
                )
            # Allocate only after the document is valid: a rejected build consumes no id.
            snapshot_id = self._ids.allocate("snapshot", self.match_id)
            document["snapshot_id"] = snapshot_id
            self._snapshot_id_floor = max(
                self._snapshot_id_floor, int(snapshot_id[5:])
            )
            self._snapshots.put_alias(emitted_key, document)
            return document

        return self._snapshots.get_or_create(request_key, build)

    def restore_snapshots(self, snapshots: Sequence[Mapping[str, Any]]) -> int:
        """Seed the dedupe cache and id sequence from already-published snapshots.

        A restarted runner must keep requirement 1.4's one-id-per-request guarantee
        across processes. Every restored document is schema-validated and recomputed
        against the current event stream before it can enter the cache; a mismatch is
        an error, never silently repaired.
        """
        documents = [dict(snapshot) for snapshot in snapshots]
        if not documents:
            return 0
        match_id = self.match_id
        seen: set[str] = set()
        for document in documents:
            if document.get("match_id") != match_id:
                raise StatsRequestError(
                    "restored snapshot belongs to a different match: "
                    f"{document.get('match_id')!r}"
                )
            if document.get("stats_engine_version") != self._version:
                raise StatsDocumentError(
                    "restored snapshot has a different stats engine version: "
                    f"{document.get('stats_engine_version')!r}"
                )
            snapshot_id = document.get("snapshot_id")
            if (
                not isinstance(snapshot_id, str)
                or not snapshot_id.startswith("snap_")
                or len(snapshot_id) != 12
                or not snapshot_id[5:].isdigit()
            ):
                raise StatsDocumentError(
                    f"restored snapshot has an invalid id {snapshot_id!r}"
                )
            if snapshot_id in seen:
                raise StatsDocumentError(
                    f"restored snapshot id {snapshot_id} appears twice"
                )
            seen.add(snapshot_id)
            try:
                ensure_finite(document, f"restored snapshot {snapshot_id}")
            except StreamValidationError as exc:
                raise StatsDocumentError(str(exc)) from exc
            errors = contracts.validate_snapshot(document)
            if errors:
                raise StatsDocumentError(
                    "restored snapshot is invalid: " + "; ".join(errors[:5])
                )
        errors = contracts.check_snapshots(documents, self._events)
        if errors:
            raise StatsDocumentError(
                "restored snapshots do not match the event stream: "
                + "; ".join(errors[:5])
            )

        highest = max(int(document["snapshot_id"][5:]) for document in documents)
        with self._lock:
            for document in documents:
                try:
                    self._snapshots.seed(document)
                except ValueError as exc:
                    raise StatsDocumentError(str(exc)) from exc
            while self._snapshot_id_floor < highest:
                self._ids.allocate("snapshot", match_id)
                self._snapshot_id_floor += 1
        return len(documents)

    def recompute(
        self,
        subject: Mapping[str, Any],
        metric: str,
        window: Mapping[str, Any],
        as_of_seq: int,
        *,
        match_id: str | None = None,
    ) -> dict[str, Any]:
        """Return the exact value (or None when undefined) plus the definitions version.

        The context cache is keyed by ``as_of_seq``, so a value computed for one as-of
        point can never be returned for another.
        """
        if match_id is not None:
            self._check_match(match_id)
        normalised_subject = self._normalise_subject(subject)
        self._normalise_metric(metric, normalised_subject["entity_type"])
        normalised_window = self._normalise_window(window, as_of_seq)
        value = self._context(as_of_seq).metric(normalised_subject, metric, normalised_window)
        if value is not None and not math.isfinite(value):
            raise StatsDocumentError(
                f"metric {metric!r} for {normalised_subject['entity_id']} is not finite; "
                "refusing to return a non-JSON number"
            )
        return {
            "value": value,
            "stats_engine_version": self._version,
        }

    def whole_match_snapshot(
        self,
        match_id: str,
        as_of_seq: int,
    ) -> dict[str, Any]:
        """The validated whole-match snapshot at ``as_of_seq``.

        The standing scheduler emits one on its schedule and at period
        boundaries; this exposes the same document on demand so the match-state
        consumer never has to borrow an older snapshot or invent one.
        """
        from .state import whole_match_snapshot

        return whole_match_snapshot(self, match_id, as_of_seq)

    def match_state(
        self,
        match_id: str,
        as_of_seq: int,
        *,
        store: DocumentStore | None = None,
    ) -> dict[str, Any]:
        """Build the validated materialized match state at ``as_of_seq``.

        The whole-match snapshot is the same request as the example fixture, so an
        earlier identical snapshot (for example from the standing scheduler) is reused
        and keeps its id.
        """
        from .state import build_match_state

        return build_match_state(
            self,
            store if store is not None else self._store,
            match_id,
            as_of_seq,
        )

    def context(self, as_of_seq: int) -> stats_ref.StatsContext:
        """Public read-only access for sibling components on the same event list."""
        return self._context(as_of_seq)

    def match_time_ms(self, as_of_seq: int) -> int:
        self._check_as_of(as_of_seq)
        return int(self._events[as_of_seq - 1]["match_time_ms"])

    def event_type(self, as_of_seq: int) -> str:
        self._check_as_of(as_of_seq)
        return str(self._events[as_of_seq - 1]["type"])

    # ------------------------------------------------------------------ internals
    def _check_match(self, match_id: str) -> None:
        if not isinstance(match_id, str) or not match_id:
            raise StatsRequestError("match_id must be a non-empty string")
        if match_id != self.match_id:
            raise StatsRequestError(
                f"match_id {match_id!r} does not match the loaded stream {self.match_id!r}"
            )

    def _check_as_of(self, as_of_seq: Any) -> None:
        if not _is_int(as_of_seq) or not 1 <= as_of_seq <= len(self._events):
            raise StatsRequestError(
                f"as_of_seq {as_of_seq!r} is outside the stream (1..{len(self._events)})"
            )

    def _context(self, as_of_seq: int) -> stats_ref.StatsContext:
        # One lock covers the event list and the LRU: get/move_to_end and build/insert
        # must be atomic or a concurrent eviction can remove the key mid-update.
        with self._lock:
            self._check_as_of(as_of_seq)
            cached = self._contexts.get(as_of_seq)
            if cached is not None:
                self._contexts.move_to_end(as_of_seq)
                return cached
            context = stats_ref.StatsContext(self._events, as_of_seq)
            self._contexts[as_of_seq] = context
            while len(self._contexts) > self._context_cache_size:
                self._contexts.popitem(last=False)
            return context

    def _normalise_window(self, window: Mapping[str, Any], as_of_seq: int) -> dict[str, int]:
        self._check_as_of(as_of_seq)
        if not isinstance(window, Mapping) or set(window) != {"from_ms", "to_ms"}:
            raise StatsRequestError("window must contain exactly from_ms and to_ms")
        from_ms, to_ms = window["from_ms"], window["to_ms"]
        if not _is_int(from_ms) or not _is_int(to_ms):
            raise StatsRequestError("window bounds must be integers")
        if from_ms < 0 or to_ms > MAX_MATCH_TIME_MS:
            raise StatsRequestError(
                f"window bounds must be inside 0..{MAX_MATCH_TIME_MS} ms"
            )
        if from_ms >= to_ms:
            raise StatsRequestError(
                f"window from_ms {from_ms} must be less than to_ms {to_ms}"
            )
        as_of_time = self._events[as_of_seq - 1]["match_time_ms"]
        if to_ms > as_of_time:
            raise StatsRequestError(
                f"window ends at {to_ms} ms, after the as-of event time {as_of_time} ms"
            )
        return {"from_ms": from_ms, "to_ms": to_ms}

    def _normalise_subject(self, subject: Mapping[str, Any]) -> dict[str, str]:
        if not isinstance(subject, Mapping) or set(subject) != {"entity_type", "entity_id"}:
            raise StatsRequestError("subject must contain exactly entity_type and entity_id")
        entity_type, entity_id = subject["entity_type"], subject["entity_id"]
        if entity_type not in ENTITY_TYPES:
            raise StatsRequestError(f"unknown entity_type {entity_type!r}")
        if not isinstance(entity_id, str) or not entity_id:
            raise StatsRequestError("entity_id must be a non-empty string")
        known = {
            "player": self._roster,
            "team": {team_id: team_id for team_id in self._teams},
            "match": {self.match_id: self.match_id} if self._events else {},
        }[entity_type]
        if entity_id not in known:
            raise StatsRequestError(f"unknown {entity_type} {entity_id!r} in this match")
        return {"entity_type": entity_type, "entity_id": entity_id}

    def _normalise_metric(self, metric: Any, entity_type: str) -> None:
        if not isinstance(metric, str) or metric not in contracts.METRIC_SCOPE:
            raise StatsRequestError(f"unknown metric {metric!r}")
        if entity_type not in contracts.METRIC_SCOPE[metric]:
            raise StatsRequestError(
                f"metric {metric!r} is not defined for a {entity_type} subject"
            )

    def _normalise_requests(
        self, requests: Sequence[Mapping[str, Any]]
    ) -> tuple[_EntityRequest, ...]:
        if isinstance(requests, (str, bytes)) or not isinstance(requests, Sequence):
            raise StatsRequestError("requests must be a sequence of subject/metrics objects")
        if not requests:
            raise StatsRequestError("requests must contain at least one subject")
        if len(requests) > MAX_ENTITIES:
            raise StatsRequestError(f"a snapshot may contain at most {MAX_ENTITIES} entities")
        normalised: list[_EntityRequest] = []
        seen_subjects: set[tuple[str, str]] = set()
        for request in requests:
            if not isinstance(request, Mapping) or set(request) != {"subject", "metrics"}:
                raise StatsRequestError(
                    "each request must contain exactly a subject and a metrics list"
                )
            subject = self._normalise_subject(request["subject"])
            key = (subject["entity_type"], subject["entity_id"])
            if key in seen_subjects:
                raise StatsRequestError(
                    f"duplicate subject {key[0]} {key[1]} in one snapshot request"
                )
            seen_subjects.add(key)
            metrics = request["metrics"]
            if isinstance(metrics, (str, bytes)) or not isinstance(metrics, Sequence):
                raise StatsRequestError("metrics must be a sequence of metric ids")
            if not metrics:
                raise StatsRequestError("each subject needs at least one metric")
            seen_metrics: set[str] = set()
            for metric in metrics:
                self._normalise_metric(metric, subject["entity_type"])
                if metric in seen_metrics:
                    raise StatsRequestError(f"duplicate metric {metric!r}")
                seen_metrics.add(metric)
            normalised.append(
                _EntityRequest(subject["entity_type"], subject["entity_id"], tuple(metrics))
            )
        return tuple(normalised)

    def _snapshot_entities(
        self,
        as_of_seq: int,
        window: dict[str, int],
        requests: Sequence[_EntityRequest],
        context: stats_ref.StatsContext,
    ) -> list[dict[str, Any]]:
        """Compute each requested metric exactly once and omit undefined values."""
        entities: list[dict[str, Any]] = []
        for request in requests:
            subject = request.subject
            metrics: dict[str, float] = {}
            for metric in request.metrics:
                value = context.metric(subject, metric, window)
                if value is None:
                    continue
                if not math.isfinite(value):
                    raise StatsDocumentError(
                        f"metric {metric!r} for {subject['entity_id']} is not finite; "
                        "refusing to emit a non-JSON number"
                    )
                metrics[metric] = value
            if metrics:
                entities.append({"subject": subject, "metrics": metrics})
        return entities

    def _build_snapshot(
        self,
        snapshot_id: str,
        as_of_seq: int,
        window: dict[str, int],
        entities: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        if not entities:
            raise StatsRequestError(
                "no requested metric is defined for this subject and window; nothing to emit"
            )
        return {
            "schema_version": SCHEMA_VERSION,
            "snapshot_id": snapshot_id,
            "match_id": self.match_id,
            "as_of_seq": as_of_seq,
            "stats_engine_version": self._version,
            "window": window,
            "entities": [copy.deepcopy(dict(entity)) for entity in entities],
        }
