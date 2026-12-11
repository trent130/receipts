"""Prometheus text exposition for the API process.

The registry is deliberately dependency-free: it renders the Prometheus text
format that the operations workbook and the deploy smoke test parse, so
``/metrics`` keeps working when ``prometheus_client`` is not installed. Metric
names and labels are the documented ``receipts_*`` contract; an unknown name or
label set is a programming error and raises instead of being emitted.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .fixtures import FixtureWorld

COUNTER = "counter"
GAUGE = "gauge"

METRIC_TYPES: dict[str, str] = {
    "receipts_documents_published_total": COUNTER,
    "receipts_documents_rejected_total": COUNTER,
    "receipts_documents_deadlettered_total": COUNTER,
    "receipts_verdicts_total": COUNTER,
    "receipts_overlay_latency_ms": GAUGE,
    "receipts_judge_available": GAUGE,
}

METRIC_LABELS: dict[str, tuple[str, ...]] = {
    "receipts_documents_published_total": ("topic",),
    "receipts_documents_rejected_total": ("topic",),
    "receipts_documents_deadlettered_total": ("topic",),
    "receipts_verdicts_total": ("status",),
    "receipts_overlay_latency_ms": ("kind", "tier"),
    "receipts_judge_available": (),
}

METRIC_HELP: dict[str, str] = {
    "receipts_documents_published_total": "Documents written to a bus topic.",
    "receipts_documents_rejected_total": "Documents rejected by a validator.",
    "receipts_documents_deadlettered_total": "Poison records routed to deadletter.",
    "receipts_verdicts_total": "Verifier verdict mix.",
    "receipts_overlay_latency_ms": "compiled_at - event_emitted_at per overlay, max.",
    "receipts_judge_available": "1 when the judge answered, 0 when it could not.",
}

# Same product rule as the overlay compiler's triggers: lower thirds carry
# narrative text, every other kind is on the fast path.
def _tier(kind: str) -> str:
    return "narrative" if kind == "lower_third" else "fast"


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _number(value: float) -> str:
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.6f}".rstrip("0").rstrip(".")


def _epoch_ms(value: str) -> float:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() * 1000.0


class Metrics:
    """The API's in-process counter and gauge registry."""

    def __init__(self) -> None:
        self._values: dict[str, dict[tuple[tuple[str, str], ...], float]] = {
            name: {} for name in METRIC_TYPES
        }

    # ------------------------------------------------------------------ record
    def _labels(
        self, name: str, labels: Mapping[str, str] | None
    ) -> tuple[tuple[str, str], ...]:
        if name not in METRIC_TYPES:
            raise ValueError(f"unknown metric {name!r}")
        expected = METRIC_LABELS[name]
        provided = dict(labels or {})
        if set(provided) != set(expected):
            raise ValueError(f"{name} takes labels {expected}, got {sorted(provided)}")
        if any(not isinstance(value, str) for value in provided.values()):
            raise ValueError(f"{name} label values must be strings")
        return tuple(sorted(provided.items()))

    def increment(
        self, name: str, labels: Mapping[str, str] | None = None, amount: float = 1.0
    ) -> None:
        family = self._labels(name, labels)
        if METRIC_TYPES[name] != COUNTER:
            raise ValueError(f"{name} is a {METRIC_TYPES[name]}, not a counter")
        if amount < 0:
            raise ValueError("counters cannot decrease")
        values = self._values[name]
        values[family] = values.get(family, 0.0) + amount

    def set_gauge(
        self, name: str, value: float, labels: Mapping[str, str] | None = None
    ) -> None:
        family = self._labels(name, labels)
        if METRIC_TYPES[name] != GAUGE:
            raise ValueError(f"{name} is a {METRIC_TYPES[name]}, not a gauge")
        self._values[name][family] = float(value)

    # ------------------------------------------------------- documented helpers
    def published(self, topic: str, amount: int = 1) -> None:
        self.increment("receipts_documents_published_total", {"topic": topic}, amount)

    def rejected(self, topic: str, amount: int = 1) -> None:
        self.increment("receipts_documents_rejected_total", {"topic": topic}, amount)

    def deadlettered(self, topic: str, amount: int = 1) -> None:
        self.increment("receipts_documents_deadlettered_total", {"topic": topic}, amount)

    def verdict(self, status: str, amount: int = 1) -> None:
        self.increment("receipts_verdicts_total", {"status": status}, amount)

    def record_latency(self, kind: str, tier: str, latency_ms: float) -> None:
        """Keep the worst observed latency per kind and tier (the HUD's bound)."""
        labels = {"kind": kind, "tier": tier}
        family = self._labels("receipts_overlay_latency_ms", labels)
        current = self._values["receipts_overlay_latency_ms"].get(family)
        value = max(0.0, float(latency_ms))
        if current is None or value > current:
            self._values["receipts_overlay_latency_ms"][family] = value

    def judge_available(self, available: bool) -> None:
        self.set_gauge("receipts_judge_available", 1.0 if available else 0.0)

    # -------------------------------------------------------------- projections
    def seed_from_world(self, world: FixtureWorld) -> None:
        """Count the fixture run this API instance serves, deterministically."""
        documents = {
            "events": world.events,
            "snapshots": world.snapshots,
            "claims": world.claims,
            "verdicts": world.verdicts,
            "overlays": world.overlays,
            "matchstate": [world.match_state],
            "recaps": [world.recap],
        }
        for topic, docs in documents.items():
            if docs:
                self.published(topic, len(docs))
        judge_answered = False
        for verdict in world.verdicts:
            self.verdict(verdict["status"])
            judge_answered = judge_answered or bool(verdict["verifier"].get("judge_deployment"))
        self.judge_available(judge_answered)
        for overlay in world.overlays:
            latency = overlay.get("latency")
            if not latency:
                continue
            total_ms = _epoch_ms(latency["compiled_at"]) - _epoch_ms(latency["event_emitted_at"])
            self.record_latency(overlay["kind"], _tier(overlay["kind"]), total_ms)

    def observe_injection(self, injection: Mapping[str, Any]) -> None:
        """The inject demo produces one rejected and one verified verdict."""
        self.verdict(injection["rejection"]["status"])
        self.verdict(injection["verification"]["status"])

    # ----------------------------------------------------------------- render
    def render(self) -> str:
        lines: list[str] = []
        for name, metric_type in METRIC_TYPES.items():
            lines.append(f"# HELP {name} {METRIC_HELP[name]}")
            lines.append(f"# TYPE {name} {metric_type}")
            entries = self._values[name]
            if not entries and not METRIC_LABELS[name]:
                entries = {(): 0.0}
            for family, value in sorted(entries.items()):
                rendered = ",".join(f'{key}="{_escape(item)}"' for key, item in family)
                suffix = f"{{{rendered}}}" if rendered else ""
                lines.append(f"{name}{suffix} {_number(value)}")
        return "\n".join(lines) + "\n"
