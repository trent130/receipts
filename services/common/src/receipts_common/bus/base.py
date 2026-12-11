"""Event bus protocol and immutable record type."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

# "notices" carries stats threshold notices. The stats runner still publishes
# them on "snapshots" (no notice schema exists yet) and the Event Hubs
# deployment has no notices hub, so adopting the topic is a stats/overlay/azure
# change; the foundation only reserves the name.
BUS_TOPICS = frozenset(
    {
        "events",
        "snapshots",
        "claims",
        "verdicts",
        "overlays",
        "matchstate",
        "recaps",
        "notices",
    }
)


@dataclass(frozen=True, slots=True)
class BusRecord:
    topic: str
    key: str
    offset: int
    doc: dict[str, Any]


class Subscription(Protocol):
    def poll(self, timeout: float | None = None) -> BusRecord | None: ...

    def commit(self, offset: int) -> None: ...


class EventBus(Protocol):
    def publish(self, topic: str, key: str, doc: dict[str, Any]) -> BusRecord: ...

    def subscribe(self, topic: str, group: str, from_offset: int = 0) -> Subscription: ...