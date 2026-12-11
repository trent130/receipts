from __future__ import annotations

import copy

from verifier import Verifier

from receipts_common.llm import LLMClient
from receipts_common.llm.cassette import CassetteStore

from .helpers import FixtureProvider, SequenceProvider, fixture_llm

MODELS = {"judge": "fixture-judge", "narrator": "fixture-narrator", "analyst": "fixture-analyst"}


def _label(labels, label_id):
    return copy.deepcopy(next(x for x in labels if x["label_id"] == label_id)["claim"])


def _stable(verdict):
    return {key: value for key, value in verdict.items() if key != "latency_ms"}


def test_judge_uses_structured_schema_and_its_own_deployment(events, claims, snapshots, labels):
    claim = _label(labels, "lb_0000011")
    provider = FixtureProvider()
    client = fixture_llm(provider)
    verifier = Verifier(
        events=events, claims=claims + [claim], snapshots=snapshots, llm=client
    )

    verdict = verifier.check(claim)

    assert verdict is not None
    assert provider.calls
    call = provider.calls[0]
    assert call["role"] == "judge"
    assert call["model"] == client.models["judge"]
    assert call["schema"]["$id"] == "urn:receipts:verifier:entailment:v1"


def test_cassette_record_then_replay_returns_the_same_verdict(
    tmp_path, events, claims, snapshots, labels
):
    claim = _label(labels, "lb_0000011")
    cassette = CassetteStore(tmp_path / "cassettes.jsonl")
    recorder = LLMClient(
        mode="record",
        provider=FixtureProvider(),
        cassette=cassette,
        models=MODELS,
        max_attempts=1,
        timeout_seconds=1,
        backoff_seconds=0,
    )
    recorded = Verifier(
        events=events, claims=claims + [claim], snapshots=snapshots, llm=recorder
    ).check(claim)

    replayer = LLMClient(mode="replay", cassette=cassette, models=MODELS)
    replayed = Verifier(
        events=events, claims=claims + [claim], snapshots=snapshots, llm=replayer
    ).check(claim)

    assert recorded is not None and replayed is not None
    assert recorded["status"] == "rejected"
    assert _stable(recorded) == _stable(replayed)


def test_replay_without_a_cassette_leaves_the_claim_pending(
    tmp_path, events, claims, snapshots, labels
):
    claim = _label(labels, "lb_0000011")
    replayer = LLMClient(
        mode="replay", cassette=CassetteStore(tmp_path / "empty.jsonl"), models=MODELS
    )

    assert (
        Verifier(
            events=events, claims=claims + [claim], snapshots=snapshots, llm=replayer
        ).check(claim)
        is None
    )


def test_invalid_judge_output_is_rejected_by_the_schema_and_leaves_pending(
    events, claims, snapshots, labels
):
    claim = _label(labels, "lb_0000011")
    provider = SequenceProvider([{"entails": "yes"}])
    verifier = Verifier(
        events=events,
        claims=claims + [claim],
        snapshots=snapshots,
        llm=fixture_llm(provider, max_attempts=1),
    )

    assert verifier.check(claim) is None


def test_judge_is_retried_then_leaves_pending(events, claims, snapshots, labels):
    claim = _label(labels, "lb_0000011")
    provider = SequenceProvider([TimeoutError("first"), TimeoutError("second")])
    verifier = Verifier(
        events=events,
        claims=claims + [claim],
        snapshots=snapshots,
        llm=fixture_llm(provider, max_attempts=2),
    )

    assert verifier.check(claim) is None
    assert provider.calls == 2


def test_judge_reason_is_recorded_as_detail_but_never_used_as_the_hint(
    events, claims, snapshots, labels
):
    claim = _label(labels, "lb_0000011")
    provider = SequenceProvider(
        [
            {
                "entails": False,
                "adds_unsupported_detail": True,
                "contradicts": False,
                "reason": "MODEL-SAID-THIS",
            }
        ]
    )
    verifier = Verifier(
        events=events,
        claims=claims + [claim],
        snapshots=snapshots,
        llm=fixture_llm(provider),
    )

    verdict = verifier.check(claim)

    assert verdict is not None
    assert verdict["rewrite_hint"] and "MODEL-SAID-THIS" not in verdict["rewrite_hint"]
    assert any(
        item.get("detail") == "MODEL-SAID-THIS" for item in verdict["checks"]
    )


def test_translation_name_drift_is_rejected_without_the_judge(events, claims, snapshots):
    claim = copy.deepcopy(claims[0])
    claim["claim_id"] = "cl_0000500"
    for rendering in claim["renderings"]:
        if rendering["lang"] == "sw":
            rendering["text"] = rendering["text"].replace("Northgate", "Kaskazini")
    provider = SequenceProvider([])
    verifier = Verifier(
        events=events, claims=[claim], snapshots=snapshots, llm=fixture_llm(provider)
    )

    verdict = verifier.check(claim)

    assert verdict is not None
    assert "translation_drift" in verdict["failure_codes"]
    assert "drops the name" in verdict["rewrite_hint"]
    assert provider.calls == 0


def test_decimal_comma_and_reordered_numbers_are_not_drift(events, claims, snapshots):
    """F5: locale decimal comma and narration order are not translation drift."""
    claim = copy.deepcopy(claims[0])
    claim["claim_id"] = "cl_0000903"
    claim["renderings"].append(
        {
            "lang": "fr",
            "text": "La première occasion de Northgate valait 0,31 xG, à la 20e seconde.",
            "origin": "translated",
            "human_reviewed": False,
        }
    )

    verdict = Verifier(events=events, claims=[claim], snapshots=snapshots).check(claim)

    assert verdict is not None
    assert "translation_drift" not in verdict["failure_codes"]


def test_grouping_and_percent_numbers_are_not_drift(events, claims, snapshots):
    """F19: 1 000 == 1000 and 31 % == 0.31 for translation comparison."""
    claim = copy.deepcopy(claims[0])
    claim["claim_id"] = "cl_0000931"
    claim["renderings"] = [
        {
            "lang": "en",
            "text": "Northgate had 1000 passes and 31 % control.",
            "origin": "authored",
            "human_reviewed": False,
        },
        {
            "lang": "fr",
            "text": "Northgate avait 1 000 passes et 0,31 de possession.",
            "origin": "translated",
            "human_reviewed": False,
        },
    ]

    verdict = Verifier(events=events, claims=[claim], snapshots=snapshots).check(claim)

    assert verdict is not None
    assert "translation_drift" not in verdict["failure_codes"]


def test_translation_meaning_is_judged(events, claims, snapshots):
    claim = copy.deepcopy(claims[0])
    claim["claim_id"] = "cl_0000501"
    for rendering in claim["renderings"]:
        if rendering["lang"] == "sw":
            rendering["text"] = rendering["text"].replace(
                "Nafasi ya kwanza", "Nafasi ya mwisho"
            )
    provider = SequenceProvider(
        [
            {
                "entails": True,
                "adds_unsupported_detail": False,
                "contradicts": False,
                "reason": "entails",
            },
            {"faithful": False, "reason": "meaning changed"},
        ]
    )
    verifier = Verifier(
        events=events, claims=[claim], snapshots=snapshots, llm=fixture_llm(provider)
    )

    verdict = verifier.check(claim)

    assert verdict is not None
    assert "translation_drift" in verdict["failure_codes"]
    assert "sw" in verdict["rewrite_hint"]
    assert provider.calls == 2


def test_verifier_never_sets_human_reviewed(events, claims, snapshots):
    original = copy.deepcopy(claims[0])
    claim = copy.deepcopy(claims[0])

    verdict = Verifier(events=events, claims=[claim], snapshots=snapshots).check(claim)

    assert verdict is not None
    assert claim == original
    assert "human_reviewed" not in verdict
