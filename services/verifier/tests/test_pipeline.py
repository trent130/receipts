from __future__ import annotations

import copy

import validate
from verifier import Verifier
from verifier.runner import VerifierRunner

from receipts_common.bus.local import LocalEventBus
from receipts_common.store.memory import MemoryStore

from .helpers import SequenceProvider, fixture_llm


def test_clean_claim_builds_a_valid_verdict(events, claims, snapshots):
    verifier = Verifier(
        events=events,
        claims=claims,
        snapshots=snapshots,
        llm=fixture_llm(),
    )

    verdict = verifier.check(claims[1])

    assert verdict is not None
    assert verdict["claim_id"] == claims[1]["claim_id"]
    assert verdict["match_id"] == claims[1]["match_id"]
    assert verdict["status"] == "verified"
    assert verdict["attempt"] == 1
    assert validate.validate_verdict(verdict) == []


def test_same_claim_returns_existing_verdict_without_duplicate(events, claims, snapshots):
    store = MemoryStore()
    verifier = Verifier(
        events=events,
        claims=claims,
        snapshots=snapshots,
        store=store,
        llm=fixture_llm(),
    )

    first = verifier.check(claims[1])
    second = verifier.check(claims[1])

    assert first == second
    assert len(store.list_documents("verdicts")) == 1


def test_attempt_number_counts_the_supersedes_lineage(events, claims, snapshots):
    store = MemoryStore()
    verifier = Verifier(
        events=events,
        claims=claims,
        snapshots=snapshots,
        store=store,
        llm=fixture_llm(),
    )
    assert verifier.check(claims[3]) is not None

    rewrite = verifier.check(claims[4])

    assert rewrite is not None
    assert rewrite["attempt"] == 2


def test_judge_failure_emits_no_verdict(events, claims, snapshots):
    provider = SequenceProvider([TimeoutError("judge unavailable")])
    verifier = Verifier(
        events=events,
        claims=claims,
        snapshots=snapshots,
        llm=fixture_llm(provider),
    )

    assert verifier.check(claims[1]) is None


def test_rejected_claim_does_not_call_the_judge(events, claims, snapshots, labels):
    corrupted = copy.deepcopy(next(x for x in labels if x["label_id"] == "lb_0000006"))
    provider = SequenceProvider([])
    verifier = Verifier(
        events=events,
        claims=claims + [corrupted["claim"]],
        snapshots=snapshots,
        llm=fixture_llm(provider),
    )

    verdict = verifier.check(corrupted["claim"])

    assert verdict is not None
    assert verdict["status"] == "rejected"
    assert "wrong_player" in verdict["failure_codes"]
    assert provider.calls == 0


def test_runner_waits_for_a_causal_dependency_and_publishes(events, claims, snapshots):
    bus = LocalEventBus()
    store = MemoryStore()
    verifier = Verifier(
        events=events,
        claims=[],
        snapshots=snapshots,
        store=store,
        bus=bus,
        llm=fixture_llm(),
    )
    runner = VerifierRunner(verifier, bus)
    causal = claims[3]
    cause = claims[1]
    effect = claims[2]

    bus.publish("claims", causal["claim_id"], causal)
    assert runner.run_once() == 0

    bus.publish("claims", cause["claim_id"], cause)
    bus.publish("claims", effect["claim_id"], effect)
    assert runner.run_once() == 3

    stored = store.list_documents("verdicts")
    assert {v["claim_id"] for v in stored} == {"cl_0000002", "cl_0000003", "cl_0000004"}
    assert len(bus.records("verdicts")) == 3


def test_runner_dead_letters_a_claim_at_the_attempt_limit(events, claims, snapshots):
    """F21: the attempt cap is caught at the runner boundary, not raised through it."""
    store = MemoryStore()
    verifier = Verifier(events=events, claims=claims, snapshots=snapshots, store=store)
    first = verifier.check(claims[3])
    tenth = copy.deepcopy(first)
    tenth["attempt"] = 10
    tenth["verdict_id"] = "vd_0000010"
    store.append("verdicts", tenth)
    bus = LocalEventBus()
    runner = VerifierRunner(verifier, bus)
    bus.publish("claims", claims[4]["claim_id"], claims[4])

    assert runner.run_once() == 0
    assert claims[4]["claim_id"] in runner.dead_letters
    assert claims[4]["claim_id"] not in runner.pending


def test_runner_retries_a_pending_claim(events, claims, snapshots, labels):
    claim = copy.deepcopy(next(x for x in labels if x["label_id"] == "lb_0000011")["claim"])
    provider = SequenceProvider(
        [
            TimeoutError("judge down"),
            {
                "entails": False,
                "adds_unsupported_detail": True,
                "contradicts": False,
                "reason": "fixture classification",
            },
        ]
    )
    bus = LocalEventBus()
    verifier = Verifier(
        events=events,
        claims=claims + [claim],
        snapshots=snapshots,
        bus=bus,
        llm=fixture_llm(provider),
    )
    runner = VerifierRunner(verifier, bus)
    bus.publish("claims", claim["claim_id"], claim)

    assert runner.run_once() == 0
    assert claim["claim_id"] in runner.pending
    assert runner.run_once() == 1
    assert claim["claim_id"] not in runner.pending
