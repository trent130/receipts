"""Translator, glossary and retry/omit tests (requirements 3.1-3.3)."""

from __future__ import annotations

import copy

import pytest
from agents.ids import ClaimIdAllocator
from agents.rules import RulesAnalyst
from agents.translator import GlossaryError, Translator, load_glossary
from agents.verifier import ContractVerifier
from helpers import load_events, load_snapshots

from receipts_common.bus import LocalEventBus
from receipts_common.io import ContractViolation
from receipts_common.llm import CassetteStore, LLMClient
from receipts_common.llm.testing import FakeLiveProvider
from receipts_common.store import MemoryStore


def english_only_claim():
    ids = ClaimIdAllocator()
    claim = RulesAnalyst(ids).claims(load_events(), snapshots=load_snapshots())[0]
    claim = copy.deepcopy(claim)
    claim["renderings"] = [r for r in claim["renderings"] if r["lang"] == "en"]
    return claim, ids


def make_translator(tmp_path, responses, probe=None):
    events, snapshots = load_events(), load_snapshots()
    claim, ids = english_only_claim()
    store, bus = MemoryStore(), LocalEventBus()
    store.append("claims", claim)

    class ProbeProvider(FakeLiveProvider):
        def complete_json(self, role, model, schema, messages, timeout):
            if probe is not None:
                probe.append(copy.deepcopy(messages))
            return super().complete_json(role, model, schema, messages, timeout)

    client = LLMClient(
        "record",
        provider=ProbeProvider(responses),
        cassette=CassetteStore(tmp_path / "translator.jsonl"),
        models={"translator": "test-translator"},
        max_attempts=1,
    )
    translator = Translator(
        client,
        store,
        bus,
        ids=ids,
        glossary_dir="config",
        max_attempts=3,
    )
    return claim, ids, store, bus, translator, events, snapshots


def test_glossaries_exist_and_validate_for_swahili_and_french():
    for lang in ("sw", "fr"):
        glossary = load_glossary("config", lang)
        assert glossary["lang"] == lang
        assert any(term["en"] == "goal" for term in glossary["terms"])
        assert all(term["translation"] for term in glossary["terms"])


def test_missing_glossary_fails_loudly(tmp_path):
    with pytest.raises(GlossaryError, match="no glossary"):
        load_glossary(tmp_path, "sw")


def test_translation_is_appended_as_claim_revision_and_verified(tmp_path):
    claim, ids, store, bus, translator, events, snapshots = make_translator(
        tmp_path,
        [{"text": "Sami Haddad afunga kwa Northgate FC; shuti hiyo ilikuwa na xG ya 0.31."}],
    )
    verifier = ContractVerifier(ids)

    outcome = translator.translate(
        claim, "sw", verifier=verifier, events=events, snapshots=snapshots
    )

    assert not outcome.omitted
    assert outcome.accepted == {
        "lang": "sw",
        "text": "Sami Haddad afunga kwa Northgate FC; shuti hiyo ilikuwa na xG ya 0.31.",
        "origin": "translated",
        "human_reviewed": False,
    }
    assert [verdict["status"] for verdict in outcome.verdicts] == ["verified"]
    revisions = store.claim_revisions(claim["claim_id"])
    assert len(revisions) == 2
    assert revisions[-1].doc["renderings"][-1]["lang"] == "sw"
    assert {v["status"] for v in store.list_documents("verdicts")} == {"verified"}
    assert [record.doc["claim_id"] for record in bus.records("claims")] == [claim["claim_id"]]


def test_failed_translation_is_retried_then_accepted(tmp_path):
    claim, ids, store, bus, translator, events, snapshots = make_translator(
        tmp_path,
        [
            {"text": "Sami Haddad afunga kwa Northgate FC; xG ilikuwa 0.32."},  # number changed
            {"text": "Sami Haddad afunga kwa Northgate FC; shuti hiyo ilikuwa na xG ya 0.31."},
        ],
    )
    verifier = ContractVerifier(ids)

    outcome = translator.translate(
        claim, "sw", verifier=verifier, events=events, snapshots=snapshots
    )

    assert [verdict["status"] for verdict in outcome.verdicts] == ["rejected", "verified"]
    assert [verdict["attempt"] for verdict in outcome.verdicts] == [1, 2]
    assert "translation_drift" in outcome.verdicts[0]["failure_codes"]
    # Only the accepted translation is stored; the rejected verdict never demotes the claim.
    assert len(store.list_documents("verdicts")) == 1
    assert store.latest_verdict(claim["claim_id"])["status"] == "verified"
    assert len(store.claim_revisions(claim["claim_id"])) == 2


def test_translation_is_omitted_after_three_rejections(tmp_path):
    claim, ids, store, bus, translator, events, snapshots = make_translator(
        tmp_path,
        [{"text": "xG ilikuwa 0.32."}, {"text": "xG ilikuwa 0.33."}, {"text": "xG ilikuwa 0.34."}],
    )
    verifier = ContractVerifier(ids)

    outcome = translator.translate(
        claim, "sw", verifier=verifier, events=events, snapshots=snapshots
    )

    assert outcome.omitted
    assert outcome.attempts == 3
    assert [verdict["status"] for verdict in outcome.verdicts] == ["rejected"] * 3
    assert store.list_documents("verdicts") == []
    assert len(store.claim_revisions(claim["claim_id"])) == 1
    assert outcome.claim == claim


def test_glossary_is_passed_to_the_translator_model(tmp_path):
    probes: list[list[dict]] = []
    claim, ids, store, bus, translator, events, snapshots = make_translator(
        tmp_path,
        [{"text": "Sami Haddad afunga kwa Northgate FC; 0.31 xG."}],
        probe=probes,
    )

    translator.translate(
        claim, "sw", verifier=ContractVerifier(ids), events=events, snapshots=snapshots
    )

    request = probes[-1][-1]["content"]
    assert "glossary" in request
    assert "umiliki wa mpira" in request  # a Swahili glossary term


def test_translating_a_language_that_already_exists_is_refused(tmp_path):
    claim, ids, store, bus, translator, events, snapshots = make_translator(
        tmp_path, [{"text": "unused"}]
    )
    claim_with_sw = copy.deepcopy(claim)
    claim_with_sw["renderings"].append(
        {"lang": "sw", "text": "x", "origin": "translated", "human_reviewed": False}
    )

    with pytest.raises(ValueError, match="already has a sw rendering"):
        translator.translate(
            claim_with_sw,
            "sw",
            verifier=ContractVerifier(ids),
            events=events,
            snapshots=snapshots,
        )


def test_translator_rejects_a_verdict_for_another_claim(tmp_path):
    claim, ids, store, bus, translator, events, snapshots = make_translator(
        tmp_path, [{"text": "[sw] Sami Haddad afunga kwa Northgate FC; 0.31 xG."}]
    )

    class MislabeledVerifier(ContractVerifier):
        def verify(self, claim, *, attempt, events, snapshots):
            verdict = super().verify(
                claim, attempt=attempt, events=events, snapshots=snapshots
            )
            verdict["claim_id"] = "cl_9999999"
            return verdict

    with pytest.raises(ContractViolation, match="does not belong"):
        translator.translate(
            claim, "sw", verifier=MislabeledVerifier(ids), events=events, snapshots=snapshots
        )
    assert len(store.claim_revisions(claim["claim_id"])) == 1
