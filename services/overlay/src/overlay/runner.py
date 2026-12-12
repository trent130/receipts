"""Local fixture/live runner for overlay compilation.

The runner is incremental: drained documents are retained, so every batch is
compiled against the full stream seen so far (a claim's ``as_of_seq`` indexes the
whole stream, not just the last batch). Overlay ids are content derived, so a
recompile reproduces the id of every already-published overlay.

Two sinks with different guarantees:

- the bus is the live channel: an overlay is published once, as soon as its
  content identity is first seen;
- the store is the append-only audit record: an overlay is stored only once the
  resolved timeline has quiesced (the match clock is past every effective end),
  because a stored record can never be retracted. Storing a running timeline
  would freeze decisions that a later batch can still change (a preemption or a
  rewrite), leaving an over-capacity or superseded stream behind.

In live mode (``live=True``) the current match clock is also passed as ``now_ms``
to the compiler, so overlays that waited past their kind's limit are dropped as
``stale``. Batch replay keeps the design's trigger-time scheduling.
"""

from __future__ import annotations

import math

from receipts_common.bus import LocalEventBus
from receipts_common.io import (
    DeadLetterRecord,
    ValidatingReader,
    ValidatingWriter,
)
from receipts_common.store import MemoryStore

from .compile import FixedClock, compile_overlays
from .config import OverlayConfig
from .metrics import metrics_http_response
from .models import CompileResult, overlay_key

TOPICS = ("events", "claims", "verdicts", "snapshots")
NOTICES = "notices"
SHOWN = ("scheduled", "preempted")

NOTICE_KEYS = frozenset(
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
NOTICE_METRICS = {"speed_kmh": "top_speed_kmh", "distance_km": "distance_km"}


def notice_errors(document: object) -> list[str]:
    """Validate the stats threshold notice convention at the boundary."""
    if not isinstance(document, dict):
        return ["notice: must be an object"]
    errors: list[str] = []
    if set(document) != NOTICE_KEYS:
        errors.append(f"notice: expected keys {sorted(NOTICE_KEYS)}")
        return errors
    if document["type"] != "threshold":
        errors.append("type: must be 'threshold'")
    if not isinstance(document["match_id"], str) or not document["match_id"]:
        errors.append("match_id: must be a non-empty string")
    for field in ("seq", "match_time_ms"):
        value = document[field]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            errors.append(f"{field}: must be a non-negative integer")
    if not isinstance(document["player_id"], str) or not document["player_id"]:
        errors.append("player_id: must be a non-empty string")
    if NOTICE_METRICS.get(document["metric"]) != document["snapshot_metric"]:
        errors.append("metric: must pair with its snapshot metric")
    for field in ("threshold", "observed"):
        value = document[field]
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value < 0
        ):
            errors.append(f"{field}: must be a finite non-negative number")
    if not isinstance(document["snapshot_id"], str) or not document["snapshot_id"]:
        errors.append("snapshot_id: must be a non-empty string")
    return errors


class OverlayRunner:
    """Drain validated topics, compile every active profile, publish and store."""

    def __init__(
        self,
        *,
        bus: LocalEventBus,
        store: MemoryStore,
        clock: FixedClock,
        config: OverlayConfig | None = None,
        group: str = "overlay",
        live: bool = False,
    ) -> None:
        self.bus = bus
        self.store = store
        self.clock = clock
        self.config = config or OverlayConfig()
        self.group = group
        self.live = live
        self.dead_letters: list[DeadLetterRecord] = []
        self.last_result: CompileResult | None = None
        self._history: dict[str, list[dict]] = {topic: [] for topic in TOPICS}
        self._notices: list[dict] = []
        self._published: set[tuple] = set()
        self._stored: set[tuple] = set()

    def _drain(self, topic: str, timeout: float = 0.0) -> list[dict]:
        subscription = self.bus.subscribe(topic, self.group)
        reader = ValidatingReader(subscription, topic)
        documents: list[dict] = []
        while (record := reader.read(timeout=timeout)) is not None:
            documents.append(record.doc)
            subscription.commit(record.offset)
        self.dead_letters.extend(reader.dead_letters)
        return documents

    def _drain_notices(self, timeout: float = 0.0) -> list[dict]:
        """Read the schema-less threshold notice convention, dead-lettering bad shape."""
        subscription = self.bus.subscribe(NOTICES, self.group)
        notices: list[dict] = []
        while (record := subscription.poll(timeout)) is not None:
            errors = notice_errors(record.doc)
            if errors:
                self.dead_letters.append(
                    DeadLetterRecord(
                        NOTICES, record.key, record.offset, record.doc, tuple(errors)
                    )
                )
            else:
                notices.append(record.doc)
            subscription.commit(record.offset)
        return notices

    @staticmethod
    def _effective_end(overlay: dict, by_id: dict[str, dict]) -> int:
        end = overlay["timing"]["start_ms"] + overlay["timing"]["duration_ms"]
        if overlay["disposition"] == "preempted":
            end = min(end, by_id[overlay["displaced_by"]]["timing"]["start_ms"])
        return end

    def run_until_idle(self, timeout: float = 0.0) -> CompileResult | None:
        batch = {
            "events": self._drain("events", timeout),
            "claims": self._drain("claims", timeout),
            "verdicts": self._drain("verdicts", timeout),
            "snapshots": self._drain("snapshots", timeout),
        }
        notices = self._drain_notices(timeout)
        if not any(batch.values()) and not notices:
            return None
        for topic, documents in batch.items():
            self._history[topic].extend(documents)
        self._notices.extend(notices)

        profiles = self.store.list_documents("profiles")
        events = self._history["events"]
        if not events or not profiles:
            self.last_result = None
            return None
        match_clock_ms = max(event["match_time_ms"] for event in events)
        result = compile_overlays(
            events=events,
            claims=self._history["claims"],
            verdicts=self._history["verdicts"],
            snapshots=self._history["snapshots"],
            profiles=profiles,
            clock=self.clock,
            config=self.config,
            threshold_notices=self._notices,
            now_ms=match_clock_ms if self.live else None,
        )

        writer = ValidatingWriter()
        published = []
        for overlay in result.overlays:
            key = overlay_key(overlay)
            if key in self._published:
                continue
            self._published.add(key)
            writer.publish(self.bus, "overlays", overlay["match_id"], overlay)
            published.append(overlay)

        by_id = {overlay["overlay_id"]: overlay for overlay in result.overlays}
        ends = [self._effective_end(overlay, by_id) for overlay in result.overlays]
        if ends and match_clock_ms > max(ends):
            # The timeline is final: no later batch can change these decisions.
            for overlay in result.overlays:
                key = overlay_key(overlay)
                if key in self._stored:
                    continue
                writer.append(self.store, "overlays", overlay)
                self._stored.add(key)

        self.last_result = CompileResult(published, result.metrics)
        return self.last_result

    def metrics_response(self, path: str = "/metrics") -> tuple[int, dict[str, str], str]:
        latency = self.last_result.metrics.latency if self.last_result else {}
        density = self.last_result.metrics.density_omitted if self.last_result else 0
        unverified = self.last_result.metrics.unverified_shown if self.last_result else 0
        return metrics_http_response(
            path, latency, density_omitted=density, shown_unverified=unverified
        )
