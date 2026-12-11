"""Failure recovery primitives: retries with backoff, a circuit breaker and work items.

Work items are deliberately *not* audit documents: they track stage, attempts and a
lease so a crashed worker's item can be re-leased. Document writes stay idempotent,
so re-processing an item never duplicates claims or verdicts.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field


class CircuitOpenError(RuntimeError):
    """The dependency failed too often; callers must fall back or wait."""


class CircuitBreaker:
    """Open after ``failure_threshold`` consecutive failures; reset to try again."""

    def __init__(self, *, failure_threshold: int = 3, name: str = "llm") -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be positive")
        self.failure_threshold = failure_threshold
        self.name = name
        self._lock = threading.Lock()
        self._failures = 0
        self._open = False

    @property
    def state(self) -> str:
        with self._lock:
            return "open" if self._open else "closed"

    @property
    def consecutive_failures(self) -> int:
        with self._lock:
            return self._failures

    def call(self, function, *args, **kwargs):
        with self._lock:
            if self._open:
                raise CircuitOpenError(f"{self.name} circuit is open")
        try:
            result = function(*args, **kwargs)
        except Exception:
            self.record_failure()
            raise
        self.record_success()
        return result

    def record_failure(self) -> None:
        with self._lock:
            self._failures += 1
            if self._failures >= self.failure_threshold:
                self._open = True

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._open = False

    def reset(self) -> None:
        with self._lock:
            self._failures = 0
            self._open = False


@dataclass(slots=True)
class WorkItem:
    item_id: str
    match_id: str
    claim_id: str
    stage: str
    status: str = "pending"  # pending | in_progress | done | failed
    attempts: int = 0
    lease_until: float | None = None
    last_error: str | None = None
    history: list[str] = field(default_factory=list)


class WorkQueue:
    """In-process work-item table. A persistent implementation belongs in the Store."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: dict[str, WorkItem] = {}
        self._order: list[str] = []
        self._next = 1

    def enqueue(self, match_id: str, claim_id: str, stage: str) -> WorkItem:
        with self._lock:
            for item in self._items.values():
                if (item.match_id, item.claim_id, item.stage) == (match_id, claim_id, stage):
                    return item
            item = WorkItem(f"wi_{self._next:06d}", match_id, claim_id, stage)
            self._next += 1
            self._items[item.item_id] = item
            self._order.append(item.item_id)
            return item

    def get(self, item_id: str) -> WorkItem | None:
        with self._lock:
            return self._items.get(item_id)

    def items(self) -> list[WorkItem]:
        with self._lock:
            return [self._items[item_id] for item_id in self._order]

    def lease(self, *, now: float, ttl: float = 30.0) -> WorkItem | None:
        if ttl <= 0:
            raise ValueError("ttl must be positive")
        with self._lock:
            for item_id in self._order:
                item = self._items[item_id]
                if item.status == "pending":
                    return self._lease_locked(item, now, ttl)
        return None

    def lease_item(self, item_id: str, *, now: float, ttl: float = 30.0) -> WorkItem:
        if ttl <= 0:
            raise ValueError("ttl must be positive")
        with self._lock:
            item = self._items[item_id]
            if item.status != "pending":
                raise ValueError(f"work item {item_id} is {item.status}, not pending")
            return self._lease_locked(item, now, ttl)

    @staticmethod
    def _lease_locked(item: WorkItem, now: float, ttl: float) -> WorkItem:
        item.status = "in_progress"
        item.attempts += 1
        item.lease_until = now + ttl
        item.history.append(f"leased attempt {item.attempts}")
        return item

    def complete(self, item_id: str) -> None:
        with self._lock:
            item = self._items[item_id]
            item.status = "done"
            item.lease_until = None
            item.history.append("done")

    def release(self, item_id: str, error: str) -> None:
        with self._lock:
            item = self._items[item_id]
            item.status = "pending"
            item.lease_until = None
            item.last_error = error
            item.history.append(f"released: {error}")

    def recover_expired(self, *, now: float) -> list[WorkItem]:
        recovered = []
        with self._lock:
            for item in self._items.values():
                if (
                    item.status == "in_progress"
                    and item.lease_until is not None
                    and item.lease_until <= now
                ):
                    item.status = "pending"
                    item.lease_until = None
                    item.history.append("lease expired, re-queued")
                    recovered.append(item)
        return recovered


def run_with_retries(
    function,
    *,
    max_attempts: int = 3,
    backoff_seconds: float = 0.0,
    sleep=time.sleep,
):
    """Retry with exponential backoff, re-raising the final failure."""
    if max_attempts < 1:
        raise ValueError("max_attempts must be positive")
    if backoff_seconds < 0:
        raise ValueError("backoff_seconds cannot be negative")
    last_error: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return function()
        except Exception as exc:  # noqa: BLE001 - retried, then re-raised
            last_error = exc
            if attempt < max_attempts:
                sleep(backoff_seconds * (2 ** (attempt - 1)))
    assert last_error is not None
    raise last_error
