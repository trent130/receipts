"""Local fixture/live runner for overlay compilation."""

from __future__ import annotations

from receipts_common.bus import LocalEventBus, Subscription
from receipts_common.io import (
    ContractViolation,
    DeadLetterRecord,
    ValidatingReader,
    ValidatingWriter,
    validate_document,
)
from receipts_common.store import MemoryStore

from .compile import FixedClock, compile_overlays
from .config import OverlayConfig
from .metrics import metrics_http_response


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
    ) -> None:
        self.bus = bus
        self.store = store
        self.clock = clock
        self.config = config or OverlayConfig()
        self.group = group
        self.dead_letters: list[DeadLetterRecord] = []
        self.last_result = None

    def _drain(self, topic: str, timeout: float = 0.0) -> list[dict]:
        subscription = self.bus.subscribe(topic, self.group)
        reader = ValidatingReader(subscription, topic)
        documents: list[dict] = []
        while (record := reader.read(timeout=timeout)) is not None:
            documents.append(record.doc)
            subscription.commit(record.offset)
        self.dead_letters.extend(reader.dead_letters)
        return documents

    def _drain_snapshots(
        self, subscription: Subscription, timeout: float = 0.0
    ) -> tuple[list[dict], list[dict]]:
        """Split stats threshold notices (non-contract docs) from contract snapshots."""
        snapshots: list[dict] = []
        notices: list[dict] = []
        while (record := subscription.poll(timeout)) is not None:
            if record.doc.get("type") == "threshold":
                notices.append(record.doc)
            else:
                try:
                    validate_document("snapshots", record.doc)
                    snapshots.append(record.doc)
                except ContractViolation as exc:
                    self.dead_letters.append(
                        DeadLetterRecord(
                            "snapshots", record.key, record.offset, record.doc, exc.errors
                        )
                    )
            subscription.commit(record.offset)
        return snapshots, notices

    def run_until_idle(self, timeout: float = 0.0):
        events = self._drain("events", timeout)
        claims = self._drain("claims", timeout)
        verdicts = self._drain("verdicts", timeout)
        snapshots, notices = self._drain_snapshots(
            self.bus.subscribe("snapshots", self.group), timeout
        )
        profiles = self.store.list_documents("profiles")
        if not events or not profiles:
            self.last_result = None
            return None
        result = compile_overlays(
            events=events,
            claims=claims,
            verdicts=verdicts,
            snapshots=snapshots,
            profiles=profiles,
            clock=self.clock,
            config=self.config,
            threshold_notices=notices,
        )
        writer = ValidatingWriter()
        for overlay in result.overlays:
            writer.append(self.store, "overlays", overlay)
            writer.publish(self.bus, "overlays", overlay["match_id"], overlay)
        self.last_result = result
        return result

    def metrics_response(self, path: str = "/metrics") -> tuple[int, dict[str, str], str]:
        latency = self.last_result.metrics.latency if self.last_result else {}
        density = self.last_result.metrics.density_omitted if self.last_result else 0
        return metrics_http_response(path, latency, density_omitted=density)
