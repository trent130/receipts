"""Deterministic contract Verifier tests (requirements 2.2-2.4, fail-closed policy)."""

from __future__ import annotations

import copy

import pytest
import validate as contracts
from agents.ids import ClaimIdAllocator
from agents.rules import RulesAnalyst
from agents.verifier import ContractVerifier
from agents.workflow import AgentWorkflow
from helpers import FixedNarrator, load_events, load_snapshots

from receipts_common.bus import LocalEventBus
from receipts_common.io import ContractViolation
from receipts_common.store import MemoryStore


def fixture_claims():
    ids = ClaimIdAllocator()
    claims = RulesAnalyst(ids).claims(load_events(), snapshots=load_snapshots())
    return claims, ids


def verify(claim, ids, *, events=None, snapshots=None, attempt=1):
    return ContractVerifier(ids).verify(
        claim,
        attempt=attempt,
        events=events or load_events(),
        snapshots=snapshots or load_snapshots(),
    )


def test_valid_fixture_claims_produce_schema_valid_verified_verdicts():
    claims, ids = fixture_claims()

    for claim in claims:
        verdict = verify(claim, ids)

        assert contracts.validate_verdict(verdict) == []
        assert verdict["status"] == "verified"
        assert verdict["claim_id"] == claim["claim_id"]
        assert verdict["match_id"] == claim["match_id"]
        assert verdict["attempt"] == 1
        assert verdict["failure_codes"] == []
        assert verdict["verifier"]["stats_engine_version"] == "0.1.0"
        assert {check["check"] for check in verdict["checks"]} >= {
            "evidence_resolves",
            "evidence_within_as_of",
            "evidence_supports_assertion",
            "rendering_entails_assertion",
        }


def test_future_evidence_is_rejected_and_the_hint_names_the_problem():
    claims, ids = fixture_claims()
    claim = copy.deepcopy(claims[0])
    claim["evidence"][0]["event_id"] = "ev_0000016"  # period_end is after as_of_seq 15

    verdict = verify(claim, ids)

    assert verdict["status"] == "rejected"
    assert "future_leak" in verdict["failure_codes"]
    assert "as_of" in verdict["rewrite_hint"]


def test_numeric_contradiction_is_rejected_with_wrong_value():
    claims, ids = fixture_claims()
    claim = copy.deepcopy(claims[1])
    claim["assertion"]["relation"] = "less"

    verdict = verify(claim, ids)

    assert verdict["status"] == "rejected"
    assert verdict["failure_codes"] == ["wrong_value"]
    assert "recomputed" in verdict["rewrite_hint"]


def test_rendering_with_an_unsupported_number_is_rejected():
    claims, ids = fixture_claims()
    claim = copy.deepcopy(claims[0])
    claim["renderings"][0]["text"] += " It was worth 9.9 xG."

    verdict = verify(claim, ids)

    assert verdict["status"] == "rejected"
    assert verdict["failure_codes"][0] == "rendering_adds_detail"
    assert "9.9" in verdict["rewrite_hint"]


def test_rendering_with_a_contradicting_score_is_rejected():
    claims, ids = fixture_claims()
    claim = copy.deepcopy(claims[1])
    claim["renderings"][0]["text"] = "At this break, Northgate FC lead Aldermoor United 2-0."

    verdict = verify(claim, ids)

    assert verdict["status"] == "rejected"
    assert "rendering_contradicts" in verdict["failure_codes"]
    english = next(c for c in verdict["checks"] if c.get("lang") == "en")
    assert english["expected"] == "1-0"


def test_changed_number_in_a_translation_is_rejected_as_drift():
    claims, ids = fixture_claims()
    claim = copy.deepcopy(claims[0])
    claim["renderings"].append(
        {
            "lang": "sw",
            "text": "Sami Haddad afunga kwa Northgate FC; shuti hiyo ilikuwa na xG ya 0.32.",
            "origin": "translated",
            "human_reviewed": False,
        }
    )

    verdict = verify(claim, ids)

    assert verdict["status"] == "rejected"
    assert "translation_drift" in verdict["failure_codes"]
    assert any(
        check.get("lang") == "sw" for check in verdict["checks"] if check["status"] == "fail"
    )


def test_causal_claim_fails_closed_without_dependency_verdicts():
    claims, ids = fixture_claims()
    claim = copy.deepcopy(claims[0])
    claim["assertion"] = {
        "kind": "causal_explanation",
        "cause_claim_id": "cl_0000901",
        "effect_claim_id": "cl_0000902",
        "mechanism": "Pressure forced the turnover.",
    }
    claim["evidence"] = []
    claim["depends_on"] = ["cl_0000901", "cl_0000902"]

    verdict = verify(claim, ids)

    assert verdict["status"] == "rejected"
    assert "unsupported_causal" in verdict["failure_codes"]


def test_schema_invalid_claim_is_never_given_a_verdict():
    claims, ids = fixture_claims()
    claim = copy.deepcopy(claims[0])
    del claim["match_id"]

    with pytest.raises(ContractViolation):
        verify(claim, ids)


def test_workflow_rewrite_loop_with_the_contract_verifier():
    claims, ids = fixture_claims()
    claim = copy.deepcopy(claims[0])
    claim["renderings"][0]["text"] += " It was worth 9.9 xG."
    store = MemoryStore()
    narrator = FixedNarrator(ids, ["Sami Haddad scored for Northgate FC."])
    workflow = AgentWorkflow(
        store, LocalEventBus(), ContractVerifier(ids), narrator=narrator, ids=ids
    )

    result = workflow.process_claim(claim, load_events(), load_snapshots())

    assert not result.abandoned
    assert [verdict["status"] for verdict in result.verdicts] == ["rejected", "verified"]
    assert result.final_claim["supersedes"] == claim["claim_id"]
    assert store.latest_verdict(result.final_claim["claim_id"])["status"] == "verified"
    assert store.eligible_claims(claim["match_id"], claim["as_of_seq"]) == [result.final_claim]
