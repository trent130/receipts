"""Server-sent events: deterministic framing and replay-driven iterators.

The iterators are plain (sync) generators over an injectable clock controller
and sleep function, so the exact bytes can be asserted in tests without any
real waiting. The HTTP layer wraps them in a Starlette ``StreamingResponse``.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterable, Iterator
from typing import Any

from .replay import ReplayController


def sse(event: str, data: Any, event_id: str | int | None = None) -> str:
    lines = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"event: {event}")
    payload = json.dumps(
        data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    lines.append(f"data: {payload}")
    return "\n".join(lines) + "\n\n"


def event_stream(
    controller: ReplayController,
    events: list[dict[str, Any]],
    *,
    since_seq: int = 0,
    limit: int | None = None,
    tick_seconds: float = 0.05,
    sleep: Callable[[float], None] = time.sleep,
) -> Iterator[str]:
    """Yield events as the replay clock reaches them, then clock ticks.

    ``since_seq`` is the last seq already delivered (resume). The iterator ends
    once everything is delivered and the replay is paused at the end, so tests
    can drain it deterministically by seeking to the end first.
    """
    start = max(0, since_seq)
    sent = start
    yield sse("state", controller.state())
    delivered = 0
    while True:
        position = controller.position_ms()
        while sent < len(events) and events[sent]["match_time_ms"] <= position:
            event = events[sent]
            yield sse("event", event, event_id=event["seq"])
            sent += 1
            delivered += 1
            if limit is not None and delivered >= limit:
                yield sse("end", {"reason": "limit", "last_seq": sent})
                return
        yield sse("clock", controller.clock())
        if sent >= len(events) and (not controller.playing or position >= controller.duration_ms):
            yield sse("end", {"reason": "complete", "last_seq": sent})
            return
        sleep(tick_seconds)


def state_stream(
    controller: ReplayController,
    *,
    limit: int | None = None,
    tick_seconds: float = 0.05,
    sleep: Callable[[float], None] = time.sleep,
) -> Iterator[str]:
    """Yield replay state once, then clock ticks (optionally bounded for tests)."""
    yield sse("state", controller.state())
    ticks = 0
    while True:
        yield sse("clock", controller.clock())
        ticks += 1
        if limit is not None and ticks >= limit:
            return
        sleep(tick_seconds)


def overlay_stream(
    controller: ReplayController,
    items: Iterable[dict[str, Any]],
    *,
    since_ms: int = 0,
    limit: int | None = None,
    tick_seconds: float = 0.05,
    sleep: Callable[[float], None] = time.sleep,
) -> Iterator[str]:
    """Yield overlay envelopes when the replay clock reaches their start.

    ``items`` must already be ordered by ``start_ms`` (see ``views.overlay_view``).
    ``since_ms`` skips envelopes that start before a resumed clock position.
    """
    ordered = list(items)
    index = 0
    delivered = 0
    yield sse("state", controller.state())
    while True:
        position = controller.position_ms()
        while index < len(ordered) and ordered[index]["start_ms"] <= position:
            item = ordered[index]
            index += 1
            if item["start_ms"] < since_ms:
                continue
            yield sse("overlay", item, event_id=item["start_ms"])
            delivered += 1
            if limit is not None and delivered >= limit:
                yield sse("end", {"reason": "limit", "last_start_ms": item["start_ms"]})
                return
        yield sse("clock", controller.clock())
        if index >= len(ordered) and (not controller.playing or position >= controller.duration_ms):
            yield sse(
                "end",
                {
                    "reason": "complete",
                    "last_start_ms": ordered[-1]["start_ms"] if ordered else None,
                },
            )
            return
        sleep(tick_seconds)
