"""Workflow, verifier handoff, and rewrite-loop tests (requirements 2.2-2.4, 4.1-4.3)."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest
from agents.ids import ClaimIdAllocator
from agents.rules import RulesAnalyst
from agents.workflow import LINEAGE_GRAPH, Abandonment, AgentWorkflow
from helpers import FixedNarrator

from receipts_common.bus import LocalEventBus
from receipts_common.io import ContractViolation
from receipts_common.store import MemoryStore

ROOT = Path(__file__).resolve().parents[3]
VALID = ROOT / "contracts" / "examples" / "valid"


def load_events() -> list[dict]:
    return [
        json.loads(line)
        for line in (VALID / "match_stream.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def load_snapshots() -> list[dict]:
    return json.loads((VALID / "snapshots.json").read_text(encoding="utf-8"))


class ScriptedVerifier:
    def __init__(self, statuses: list[str], *, ids: ClaimIdAllocator | None = None):
        self.statuses = iter(statuses)
        self.ids = ids or ClaimIdAllocator()
        self.calls = []

    def status_for(self, claim, attempt) -> str:
        return next(self.statuses)

    def verify(self, claim, *, attempt, events, snapshots):
        self.calls.append((claim, attempt))
        status = self.status_for(claim, attempt)
        checks = [
            {
                "check": "rendering_entails_assertion",
                "status": "pass" if status == "verified" else "fail",
                "lang": "en",
            }
        ]
        return {
            "schema_version": "1.0.0",
            "verdict_id": self.ids.allocate("verdict", claim["match_id"]),
            "claim_id": claim["claim_id"],
            "match_id": claim["match_id"],
            "attempt": attempt,
            "verifier": {
                "version": "0.1.0",
                "stats_engine_version": "0.1.0",
                "judge_deployment": None,
            },
            "status": status,
            "checks": checks,
            "failure_codes": [] if status == "verified" else ["rendering_adds_detail"],
            **(
                {"rewrite_hint": "Use only the supported mechanism."}
                if status == "rejected"
                else {}
            ),
            "latency_ms": 1,
        }


def first_rule_claim():
    ids = ClaimIdAllocator()
    claim = RulesAnalyst(ids).claims(load_events(), snapshots=load_snapshots())[0]
    return claim, ids


def test_verified_claims_are_stored_and_published_without_duplicates():
    claim, ids = first_rule_claim()
    store = MemoryStore()
    bus = LocalEventBus()
    verifier = ScriptedVerifier(["verified", "verified"], ids=ids)
    workflow = AgentWorkflow(store, bus, verifier, ids=ids)

    first = workflow.process_claim(claim, load_events(), load_snapshots())
    second = workflow.process_claim(claim, load_events(), load_snapshots())

    assert first.final_claim == claim
    assert second.final_claim == claim
    assert store.list_documents("claims") == [claim]
    assert len(store.list_documents("verdicts")) == 1
    assert len(bus.records("claims")) == 1
    assert len(bus.records("verdicts")) == 1
    assert store.eligible_claims(claim["match_id"], claim["as_of_seq"]) == [claim]
    assert len(verifier.calls) == 1


def test_rejection_hands_failure_codes_and_hint_to_narrator_and_reverifies():
    claim, ids = first_rule_claim()
    store = MemoryStore()
    bus = LocalEventBus()
    verifier = ScriptedVerifier(["rejected", "verified"], ids=ids)
    narrator = FixedNarrator(ids, ["Northgate scored from a 0.31 xG chance."])
    workflow = AgentWorkflow(store, bus, verifier, narrator=narrator, ids=ids)

    result = workflow.process_claim(claim, load_events(), load_snapshots())

    assert narrator.calls == [
        (claim["claim_id"], "Use only the supported mechanism.", "broadcaster")
    ]
    assert result.verdicts[0]["attempt"] == 1
    assert result.verdicts[-1]["attempt"] == 2
    assert result.final_claim["supersedes"] == claim["claim_id"]
    assert result.final_claim["assertion"] == claim["assertion"]
    assert result.final_claim["evidence"] == claim["evidence"]
    assert store.list_documents("claims") == [claim, result.final_claim]
    assert not result.abandoned


def test_third_rejection_falls_back_to_original_template_when_it_verifies():
    claim, ids = first_rule_claim()
    store = MemoryStore()
    verifier = ScriptedVerifier(["rejected", "rejected", "rejected", "verified"], ids=ids)
    narrator = FixedNarrator(ids, ["First rewrite.", "Second rewrite."])
    workflow = AgentWorkflow(
        store,
        LocalEventBus(),
        verifier,
        narrator=narrator,
        ids=ids,
        max_attempts=3,
    )

    result = workflow.process_claim(claim, load_events(), load_snapshots())

    assert not result.abandoned
    assert result.final_claim["renderings"][0]["text"] == claim["renderings"][0]["text"]
    assert result.final_claim["supersedes"] == result.claims[-2]["claim_id"]
    assert [verdict["attempt"] for verdict in result.verdicts] == [1, 2, 3, 4]
    assert store.latest_verdict(result.final_claim["claim_id"])["status"] == "verified"


def test_third_rejection_with_failed_fallback_abandons_the_lineage():
    claim, ids = first_rule_claim()
    store = MemoryStore()
    verifier = ScriptedVerifier(["rejected", "rejected", "rejected", "rejected"], ids=ids)
    narrator = FixedNarrator(ids, ["First rewrite.", "Second rewrite."])
    workflow = AgentWorkflow(
        store,
        LocalEventBus(),
        verifier,
        narrator=narrator,
        ids=ids,
        max_attempts=3,
    )

    result = workflow.process_claim(claim, load_events(), load_snapshots())

    assert result.abandoned
    assert isinstance(result.abandonment, Abandonment)
    assert result.abandonment.reason == "rewrite_limit"
    assert result.abandonment.failure_codes == ["rendering_adds_detail"]
    assert store.eligible_claims(claim["match_id"], claim["as_of_seq"]) == []


def test_verifier_protocol_rejection_requires_a_rewrite_hint():
    claim, ids = first_rule_claim()

    class BadVerifier(ScriptedVerifier):
        def verify(self, claim, *, attempt, events, snapshots):
            verdict = super().verify(claim, attempt=attempt, events=events, snapshots=snapshots)
            verdict.pop("rewrite_hint", None)
            return verdict

    workflow = AgentWorkflow(MemoryStore(), LocalEventBus(), BadVerifier(["rejected"]), ids=ids)
    with pytest.raises(ValueError, match="rewrite_hint"):
        workflow.process_claim(claim, load_events(), load_snapshots())


def test_declared_graph_has_the_required_handoffs_and_conditional_edges():
    assert LINEAGE_GRAPH.outgoing("analyst") == ["narrator"]
    assert LINEAGE_GRAPH.outgoing("narrator") == ["verifier"]
    assert LINEAGE_GRAPH.outgoing("verifier", condition="rejected") == ["narrator"]
    assert LINEAGE_GRAPH.outgoing("verifier", condition="verified") == ["translator", "overlay"]
    assert LINEAGE_GRAPH.outgoing("verifier", condition="abandoned") == ["archive"]


def test_agents_coordinate_only_through_the_store_and_bus():
    claim, ids = first_rule_claim()
    store, bus = MemoryStore(), LocalEventBus()
    workflow = AgentWorkflow(store, bus, ScriptedVerifier(["verified"], ids=ids), ids=ids)

    workflow.process_claim(claim, load_events(), load_snapshots())

    stored_claims = store.list_documents("claims")
    published_claims = [record.doc for record in bus.records("claims")]
    stored_verdicts = store.list_documents("verdicts")
    published_verdicts = [record.doc for record in bus.records("verdicts")]
    assert stored_claims == published_claims == [claim]
    assert stored_verdicts == published_verdicts
    # No side channel: the only mutable state the workflow holds is its collaborators.
    assert workflow.narrator is None


def test_process_claims_runs_lineages_concurrently_and_keeps_each_lineage_ordered():
    events, snapshots = load_events(), load_snapshots()
    ids = ClaimIdAllocator()
    first, second = RulesAnalyst(ids).claims(events, snapshots=snapshots)
    order: list[tuple[str, int]] = []
    lock = threading.Lock()
    active = 0
    max_active = 0

    class ObservingVerifier(ScriptedVerifier):
        def verify(self, claim, *, attempt, events, snapshots):
            nonlocal active, max_active
            with lock:
                order.append((claim["claim_id"], attempt))
                active += 1
                max_active = max(max_active, active)
            try:
                time.sleep(0.03)  # hold the worker so a second lineage can overlap
                return super().verify(claim, attempt=attempt, events=events, snapshots=snapshots)
            finally:
                with lock:
                    active -= 1

    class AttemptVerifier(ObservingVerifier):
        """Status is a pure function of (claim, attempt), never of thread order."""

        def __init__(self, reject_first_attempt_for: set[str], *, ids):
            super().__init__([], ids=ids)
            self.reject_first_attempt_for = reject_first_attempt_for

        def status_for(self, claim, attempt) -> str:
            return (
                "rejected"
                if attempt == 1 and claim["claim_id"] in self.reject_first_attempt_for
                else "verified"
            )

    verifier = AttemptVerifier({first["claim_id"]}, ids=ids)
    narrator = FixedNarrator(ids, ["Only the supported mechanism happened."])
    workflow = AgentWorkflow(MemoryStore(), LocalEventBus(), verifier, narrator=narrator, ids=ids)

    results = workflow.process_claims([first, second], events, snapshots, max_workers=2)

    assert max_active >= 2, "lineages did not run concurrently"
    assert results[0].claims[0]["claim_id"] == first["claim_id"]
    assert results[0].verdicts[0]["attempt"] == 1
    assert results[0].verdicts[-1]["attempt"] == 2
    lineage_ids = {claim["claim_id"] for claim in results[0].claims}
    attempts_for_first = [attempt for cid, attempt in order if cid in lineage_ids]
    assert attempts_for_first == [1, 2]
    assert results[0].final_claim["supersedes"] == first["claim_id"]
    assert results[1].final_claim["claim_id"] == second["claim_id"]
    assert len({result.final_claim["claim_id"] for result in results}) == 2


def test_workflow_seeds_the_allocator_so_lineage_ids_never_collide():
    claim, _ = first_rule_claim()  # created by a different allocator
    ids = ClaimIdAllocator()  # fresh: would re-issue the claim's id without seeding
    narrator = FixedNarrator(ids, ["A cleaner sentence."])
    verifier = ScriptedVerifier(["rejected", "verified"], ids=ids)
    workflow = AgentWorkflow(
        MemoryStore(), LocalEventBus(), verifier, narrator=narrator, ids=ids
    )

    result = workflow.process_claim(claim, load_events(), load_snapshots())

    lineage_ids = [c["claim_id"] for c in result.claims]
    verdict_ids = [v["verdict_id"] for v in result.verdicts]
    assert result.claims[1]["claim_id"] != claim["claim_id"]
    assert len(lineage_ids) == len(set(lineage_ids))
    assert len(verdict_ids) == len(set(verdict_ids))


def test_verdict_for_another_claim_is_rejected_at_the_boundary():
    claim, ids = first_rule_claim()

    class MislabeledVerifier(ScriptedVerifier):
        def verify(self, claim, *, attempt, events, snapshots):
            verdict = super().verify(
                claim, attempt=attempt, events=events, snapshots=snapshots
            )
            verdict["claim_id"] = "cl_9999999"
            return verdict

    workflow = AgentWorkflow(
        MemoryStore(), LocalEventBus(), MislabeledVerifier(["verified"]), ids=ids
    )

    with pytest.raises(ContractViolation, match="does not belong"):
        workflow.process_claim(claim, load_events(), load_snapshots())


def test_every_rules_claim_reaches_a_verified_verdict():
    from agents.verifier import ContractVerifier
    from helpers import build_stream, period_end, possession_change, shot, team_id

    home, away = team_id("home"), team_id("away")
    stream = build_stream(
        [
            possession_change(3, team_id=home, match_time_ms=100),
            shot(4, team_id=home, player_id="p_101", match_time_ms=500, xg=0.31),
            shot(5, team_id=home, player_id="p_101", match_time_ms=1000, outcome="goal"),
            shot(6, team_id=away, player_id="p_201", match_time_ms=2000, outcome="goal"),
            shot(7, team_id=away, player_id="p_201", match_time_ms=3000, outcome="goal"),
            period_end(8, 4000),
        ]
    )
    claims = RulesAnalyst(ClaimIdAllocator()).claims(stream)
    assert {c["assertion"]["kind"] for c in claims} >= {
        "event_occurred",
        "metric_value",
        "metric_comparison",
    }
    ids = ClaimIdAllocator()
    workflow = AgentWorkflow(
        MemoryStore(), LocalEventBus(), ContractVerifier(ids), ids=ids
    )

    for claim in claims:
        result = workflow.process_claim(claim, stream, [])
        assert not result.abandoned, claim["claim_id"]
        assert not result.pending, claim["claim_id"]
        assert result.verdicts[-1]["status"] == "verified", [
            check
            for check in result.verdicts[-1]["checks"]
            if check["status"] == "fail"
        ]
