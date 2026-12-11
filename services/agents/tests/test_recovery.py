"""Failure recovery tests: retries, circuit breaker, work items, crash restart (5.1-5.3)."""

from __future__ import annotations

import copy

import pytest
from agents.ids import ClaimIdAllocator
from agents.recovery import (
    CircuitBreaker,
    CircuitOpenError,
    WorkQueue,
    run_with_retries,
)
from agents.rules import RulesAnalyst
from agents.verifier import AlwaysAcceptVerifier, AlwaysRejectVerifier
from agents.workflow import AgentWorkflow
from helpers import load_events, load_snapshots

from receipts_common.bus import LocalEventBus
from receipts_common.store import MemoryStore


def first_claim():
    ids = ClaimIdAllocator()
    claim = RulesAnalyst(ids).claims(load_events(), snapshots=load_snapshots())[0]
    return claim, ids


class FailingNarrator:
    def __init__(self, error: Exception):
        self.error = error
        self.calls = 0

    def rewrite(self, claim, verdict, *, mode="broadcaster"):
        self.calls += 1
        raise self.error


class CountingNarrator:
    def __init__(self, ids):
        self.ids = ids
        self.calls = 0

    def rewrite(self, claim, verdict, *, mode="broadcaster"):
        self.calls += 1
        revised = copy.deepcopy(claim)
        revised["claim_id"] = self.ids.allocate("claim", claim["match_id"])
        revised["supersedes"] = claim["claim_id"]
        revised["renderings"] = [
            {"lang": "en", "text": "Clean rewrite.", "origin": "authored", "human_reviewed": False}
        ]
        return revised


def test_circuit_breaker_opens_after_three_consecutive_failures_and_resets():
    breaker = CircuitBreaker(failure_threshold=3)
    calls = []

    def boom():
        calls.append(1)
        raise TimeoutError("model timeout")

    for _ in range(3):
        with pytest.raises(TimeoutError):
            breaker.call(boom)
    assert breaker.state == "open"
    assert breaker.consecutive_failures == 3

    with pytest.raises(CircuitOpenError):
        breaker.call(boom)
    assert len(calls) == 3  # the open breaker never calls the dependency

    breaker.reset()
    assert breaker.call(lambda: "ok") == "ok"
    assert breaker.state == "closed"


def test_run_with_retries_uses_exponential_backoff_then_raises_the_last_error():
    sleeps = []
    attempts = []

    def flaky():
        attempts.append(1)
        if len(attempts) < 3:
            raise TimeoutError("not yet")
        return "done"

    assert (
        run_with_retries(flaky, max_attempts=3, backoff_seconds=0.1, sleep=sleeps.append)
        == "done"
    )
    assert sleeps == [0.1, 0.2]

    def always_fails():
        raise ValueError("nope")

    with pytest.raises(ValueError, match="nope"):
        run_with_retries(always_fails, max_attempts=2, sleep=lambda _: None)


def test_work_queue_leases_releases_and_recovers_expired_items():
    queue = WorkQueue()
    item = queue.enqueue("ngt-ald-demo01", "cl_0000001", "explain")
    assert queue.enqueue("ngt-ald-demo01", "cl_0000001", "explain") is item  # deduplicated

    leased = queue.lease(now=10.0, ttl=5.0)
    assert leased is item
    assert leased.status == "in_progress"
    assert leased.attempts == 1
    assert leased.lease_until == 15.0

    queue.release(item.item_id, "model timeout")
    assert item.status == "pending"
    assert item.last_error == "model timeout"

    queue.lease(now=20.0, ttl=5.0)
    recovered = queue.recover_expired(now=26.0)
    assert [i.item_id for i in recovered] == [item.item_id]
    assert item.status == "pending"
    assert item.attempts == 2
    assert "lease expired" in item.history[-1]

    queue.lease(now=30.0, ttl=5.0)
    queue.complete(item.item_id)
    assert item.status == "done"
    assert item.lease_until is None


def test_narrator_failure_is_retried_then_released_not_dropped():
    claim, ids = first_claim()
    queue = WorkQueue()
    narrator = FailingNarrator(TimeoutError("model timeout"))
    sleep_calls = []
    store = MemoryStore()
    workflow = AgentWorkflow(
        store,
        LocalEventBus(),
        AlwaysRejectVerifier(ids),
        narrator=narrator,
        ids=ids,
        work_queue=queue,
        retry_attempts=3,
        retry_backoff=0.5,
        sleep=sleep_calls.append,
    )

    result = workflow.process_claim(claim, load_events(), load_snapshots())

    assert result.pending
    assert "narrator failed" in result.error
    assert narrator.calls == 3
    assert sleep_calls == [0.5, 1.0]
    item = queue.items()[0]
    assert item.status == "pending"
    assert "narrator failed" in item.last_error
    assert item.attempts == 1

    # Restart: the same work item is re-leased and the lineage finishes without duplicates.
    restarted = AgentWorkflow(
        store,
        LocalEventBus(),
        AlwaysAcceptVerifier(ids),
        narrator=CountingNarrator(ids),
        ids=ids,
        work_queue=queue,
        clock=lambda: 10_000.0,
    )
    done = restarted.process_claim(claim, load_events(), load_snapshots())

    assert not done.pending
    assert queue.items()[0].status == "done"
    claims = store.list_documents("claims")
    verdicts = store.list_documents("verdicts")
    assert len(claims) == 2 and len(verdicts) == 2
    assert len({c["claim_id"] for c in claims}) == len(claims)
    assert len({v["verdict_id"] for v in verdicts}) == len(verdicts)
    assert store.latest_verdict(done.final_claim["claim_id"])["status"] == "verified"


def test_open_breaker_skips_the_narrator_and_marks_llm_work_pending():
    claim, ids = first_claim()
    breaker = CircuitBreaker(failure_threshold=1)
    with pytest.raises(TimeoutError):
        breaker.call(lambda: (_ for _ in ()).throw(TimeoutError("down")))
    narrator = CountingNarrator(ids)
    queue = WorkQueue()
    workflow = AgentWorkflow(
        MemoryStore(),
        LocalEventBus(),
        AlwaysRejectVerifier(ids),
        narrator=narrator,
        ids=ids,
        breaker=breaker,
        work_queue=queue,
    )

    result = workflow.process_claim(claim, load_events(), load_snapshots())

    assert result.pending
    assert "circuit open" in result.error
    assert narrator.calls == 0
    assert queue.items()[0].status == "pending"


def test_open_breaker_still_runs_the_deterministic_fast_path():
    claim, ids = first_claim()
    breaker = CircuitBreaker(failure_threshold=1)
    breaker.record_failure()
    narrator = CountingNarrator(ids)
    workflow = AgentWorkflow(
        MemoryStore(),
        LocalEventBus(),
        AlwaysAcceptVerifier(ids),
        narrator=narrator,
        ids=ids,
        breaker=breaker,
    )

    result = workflow.process_claim(claim, load_events(), load_snapshots())

    assert not result.pending
    assert result.verdicts[-1]["status"] == "verified"
    assert narrator.calls == 0


def test_expired_lease_is_recovered_on_restart():
    claim, ids = first_claim()
    queue = WorkQueue()
    store = MemoryStore()
    item = queue.enqueue(claim["match_id"], claim["claim_id"], "explain")
    queue.lease_item(item.item_id, now=100.0, ttl=5.0)

    restarted = AgentWorkflow(
        store,
        LocalEventBus(),
        AlwaysAcceptVerifier(ids),
        ids=ids,
        work_queue=queue,
        clock=lambda: 106.0,
    )
    result = restarted.process_claim(claim, load_events(), load_snapshots())

    assert not result.pending
    assert item.status == "done"
    assert item.attempts == 2
    assert any("lease expired" in entry for entry in item.history)
