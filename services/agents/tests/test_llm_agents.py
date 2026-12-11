"""Cassette-backed Narrator and Insight Analyst tests (requirements 1.2, 1.4, 2.1, 2.3)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from agents.analyst import InsightAnalyst
from agents.ids import ClaimIdAllocator
from agents.narrator import Narrator
from agents.rules import RulesAnalyst
from agents.verifier import ContractVerifier
from agents.workflow import AgentWorkflow

from receipts_common.bus import LocalEventBus
from receipts_common.llm import CassetteNotFoundError, CassetteStore, LLMClient
from receipts_common.llm.testing import FakeLiveProvider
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


def fixture_claim():
    ids = ClaimIdAllocator()
    claim = RulesAnalyst(ids).claims(load_events(), snapshots=load_snapshots())[0]
    return claim, ids


def verdict(claim, *, attempt=1, rejected=True):
    return {
        "verdict_id": f"vd_{attempt:07d}",
        "claim_id": claim["claim_id"],
        "match_id": claim["match_id"],
        "attempt": attempt,
        "status": "rejected" if rejected else "verified",
        "checks": [
            {
                "check": "rendering_entails_assertion",
                "status": "fail" if rejected else "pass",
                "lang": "en",
                "detail": "The rendering adds an unsupported claim.",
            }
        ],
        "failure_codes": ["rendering_adds_detail"] if rejected else [],
        "rewrite_hint": "Use only the factual assertion and evidence.",
    }


def test_narrator_rewrite_replays_exact_cassette_without_mutating_semantics(tmp_path):
    claim, ids = fixture_claim()
    cassette = CassetteStore(tmp_path / "cassettes.jsonl")
    messages_probe = []

    class ProbeProvider(FakeLiveProvider):
        def complete_json(self, role, model, schema, messages, timeout):
            messages_probe.append(copy.deepcopy(messages))
            return super().complete_json(role, model, schema, messages, timeout)

    provider = ProbeProvider([{"text": "Sami Haddad struck with a 0.31 xG chance."}])
    recorder = LLMClient(
        "record",
        provider=provider,
        cassette=cassette,
        models={"narrator": "test-narrator"},
        max_attempts=1,
    )
    narrator = Narrator(recorder, ids=ids)

    first = narrator.rewrite(claim, verdict(claim), mode="analyst")
    replay_client = LLMClient(
        "replay", cassette=cassette, models={"narrator": "test-narrator"}
    )
    second = Narrator(replay_client, ids=ids).rewrite(
        claim, verdict(claim), mode="analyst"
    )

    assert first["renderings"][0]["text"] == "Sami Haddad struck with a 0.31 xG chance."
    assert second["renderings"] == first["renderings"]
    assert first["assertion"] == claim["assertion"]
    assert first["evidence"] == claim["evidence"]
    assert first["depends_on"] == claim["depends_on"]
    assert first["supersedes"] == claim["claim_id"]
    assert first["claim_id"] != claim["claim_id"]
    assert "unsupported claim" in messages_probe[0][-1]["content"]
    assert "Use only the factual assertion" in messages_probe[0][-1]["content"]


def test_narrator_replay_miss_fails_loudly(tmp_path):
    claim, ids = fixture_claim()
    narrator = Narrator(
        LLMClient("replay", cassette=CassetteStore(tmp_path / "empty.jsonl")), ids=ids
    )
    with pytest.raises(CassetteNotFoundError):
        narrator.rewrite(claim, verdict(claim))


def test_propose_claim_validates_and_system_sets_identity_fields():
    claim, ids = fixture_claim()
    analyst = InsightAnalyst(
        MemoryStore(),
        ids=ids,
        run_id="run_insight001",
    )
    analyst.ingest(load_events(), load_snapshots())
    proposal = {
        "assertion": {
            "kind": "event_occurred",
            "event_type": "pressure",
            "subject": {"entity_type": "player", "entity_id": "p_205"},
            "window": {"from_ms": 4000, "to_ms": 6100},
            "attributes": {"forced_turnover": True},
        },
        "evidence": [
            {"kind": "event", "event_id": "ev_0000006", "role": "primary"}
        ],
        "draft_rendering": "Ali Karimi forced a turnover with a 1.8 second pressure.",
        "salience": 0.91,
        "as_of_seq": 8,
    }
    result = analyst.propose_claim(proposal)

    assert result["claim_id"] != claim["claim_id"]
    assert result["produced_by"] == {
        "agent": "analyst",
        "run_id": "run_insight001",
        "agent_version": "0.1.0",
    }
    assert result["schema_version"] == "1.0.0"
    assert result["match_id"] == claim["match_id"]
    assert result["as_of_seq"] == 8
    assert result["salience"] == 0.91


def test_invalid_proposal_returns_schema_errors_and_does_not_allocate():
    analyst = InsightAnalyst(MemoryStore(), ids=ClaimIdAllocator())
    analyst.ingest(load_events(), load_snapshots())
    result = analyst.propose_claim(
        {
            "assertion": {"kind": "metric_value"},
            "evidence": [],
            "draft_rendering": "invalid",
            "salience": 2,
            "as_of_seq": 8,
        }
    )
    assert isinstance(result, dict)
    assert result["ok"] is False
    assert result["errors"]


def test_insight_tools_respect_as_of_and_causal_registration():
    analyst = InsightAnalyst(MemoryStore(), ids=ClaimIdAllocator())
    analyst.ingest(load_events(), load_snapshots())

    snapshot = analyst.get_snapshot(
        window={"from_ms": 0, "to_ms": 20500},
        subjects=["t_ngt"],
        metrics=["xg"],
        as_of_seq=15,
    )
    future = analyst.get_snapshot(
        window={"from_ms": 0, "to_ms": 20500},
        subjects=["t_ngt"],
        metrics=["xg"],
        as_of_seq=14,
    )
    events = analyst.list_events(
        types=["pressure", "possession_change"],
        window={"from_ms": 4000, "to_ms": 12100},
        as_of_seq=8,
    )

    assert snapshot[0]["metrics"] == {"xg": 0.31}
    assert future == []
    assert [event["seq"] for event in events] == [6, 8]
    assert analyst.causal_pattern_matches(
        window={"from_ms": 4000, "to_ms": 12100}, as_of_seq=8
    ) == [
        {
            "cause_claim_id": None,
            "effect_claim_id": None,
            "cause_event_id": "ev_0000006",
            "effect_event_id": "ev_0000008",
            "pattern": "forced_turnover_to_possession_change",
        }
    ]
    assert analyst.causal_pattern_matches(
        window={"from_ms": 4000, "to_ms": 12100}, as_of_seq=5
    ) == []


def test_causal_proposal_requires_registered_pattern_dependency():
    analyst = InsightAnalyst(MemoryStore(), ids=ClaimIdAllocator())
    analyst.ingest(load_events(), load_snapshots())
    analyst.register_claim(
        {
            "claim_id": "cl_0000901",
            "assertion": {
                "kind": "event_occurred",
                "event_type": "pressure",
                "window": {"from_ms": 4000, "to_ms": 5000},
            },
            "as_of_seq": 6,
        }
    )
    analyst.register_claim(
        {
            "claim_id": "cl_0000902",
            "assertion": {
                "kind": "event_occurred",
                "event_type": "possession_change",
                "window": {"from_ms": 6100, "to_ms": 6101},
            },
            "as_of_seq": 8,
        }
    )
    result = analyst.propose_claim(
        {
            "assertion": {
                "kind": "causal_explanation",
                "cause_claim_id": "cl_0000901",
                "effect_claim_id": "cl_0000902",
                "mechanism": "The pressure set up the turnover.",
            },
            "evidence": [],
            "depends_on": ["cl_0000901", "cl_0000902"],
            "draft_rendering": "The pressure set up the turnover.",
            "salience": 0.7,
            "as_of_seq": 8,
        }
    )
    assert result["ok"] is False
    assert "registered causal pattern" in " ".join(result["errors"])


def test_narrator_rejection_then_fix_through_the_workflow_replays_offline(tmp_path):
    claim, _ = fixture_claim()
    claim = copy.deepcopy(claim)
    claim["renderings"][0]["text"] += " It was worth 9.9 xG."
    cassette = CassetteStore(tmp_path / "rewrite.jsonl")
    provider = FakeLiveProvider(
        [
            {"text": "Sami Haddad scored for Northgate FC with 9.9 xG."},
            {"text": "Sami Haddad scored for Northgate FC."},
        ]
    )

    def run(client: LLMClient):
        ids = ClaimIdAllocator()
        workflow = AgentWorkflow(
            MemoryStore(),
            LocalEventBus(),
            ContractVerifier(ids),
            narrator=Narrator(client, ids=ids),
            ids=ids,
            max_attempts=3,
        )
        return workflow.process_claim(claim, load_events(), load_snapshots())

    recorded = run(
        LLMClient(
            "record",
            provider=provider,
            cassette=cassette,
            models={"narrator": "test-narrator"},
            max_attempts=1,
        )
    )
    replayed = run(
        LLMClient("replay", cassette=cassette, models={"narrator": "test-narrator"})
    )

    assert [verdict["status"] for verdict in recorded.verdicts] == [
        "rejected",
        "rejected",
        "verified",
    ]
    assert recorded.final_claim["renderings"][0]["text"] == "Sami Haddad scored for Northgate FC."
    assert replayed.final_claim["renderings"] == recorded.final_claim["renderings"]
    assert [verdict["status"] for verdict in replayed.verdicts] == [
        "rejected",
        "rejected",
        "verified",
    ]
