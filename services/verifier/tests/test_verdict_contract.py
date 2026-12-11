from __future__ import annotations

import copy

import stats_ref
import validate
from verifier import Verifier
from verifier.eval import evaluate_manifest
from verifier.hints import FALLBACK_HINT, HINT_TEMPLATES, hint_for
from verifier.service import VERIFIER_VERSION

from .helpers import FixtureProvider, fixture_llm

NUMERIC_KINDS = {"metric_value", "metric_comparison", "metric_trend"}


def verdict_checks(verdict):
    return {item["check"]: item["status"] for item in verdict["checks"]}


def test_verdict_records_versions_deployment_and_latency(events, claims, snapshots):
    verdict = Verifier(
        events=events, claims=claims, snapshots=snapshots, llm=fixture_llm()
    ).check(claims[1])

    assert verdict is not None
    assert verdict["claim_id"] == claims[1]["claim_id"]
    assert verdict["match_id"] == claims[1]["match_id"]
    assert verdict["attempt"] == 1
    assert verdict["verifier"]["version"] == VERIFIER_VERSION
    assert verdict["verifier"]["stats_engine_version"] == stats_ref.STATS_ENGINE_VERSION
    assert verdict["verifier"]["judge_deployment"] == "fixture-judge"
    assert isinstance(verdict["latency_ms"], int) and verdict["latency_ms"] >= 0
    assert validate.validate_verdict(verdict) == []


def test_without_a_judge_the_deployment_is_null(events, claims, snapshots):
    verdict = Verifier(events=events, claims=claims, snapshots=snapshots).check(claims[1])

    assert verdict is not None
    assert verdict["verifier"]["judge_deployment"] is None


def test_checks_are_listed_and_skipped_only_when_not_applicable(events, claims, snapshots):
    verifier = Verifier(events=events, claims=claims, snapshots=snapshots, llm=fixture_llm())
    for claim in claims:
        verdict = verifier.check(claim)
        assert verdict is not None
        kind = claim["assertion"]["kind"]
        statuses = verdict_checks(verdict)
        assert set(statuses) >= {
            "evidence_resolves",
            "evidence_within_as_of",
            "evidence_supports_assertion",
            "assertion_numeric_match",
            "causal_precedence",
            "causal_plausibility",
            "rendering_entails_assertion",
        }
        assert (statuses["assertion_numeric_match"] == "skipped") == (kind not in NUMERIC_KINDS)
        assert (statuses["causal_precedence"] == "skipped") == (kind != "causal_explanation")
        assert (statuses["causal_plausibility"] == "skipped") == (kind != "causal_explanation")
        assert (statuses["evidence_supports_assertion"] == "skipped") == (
            kind == "causal_explanation"
        )


def test_every_non_english_rendering_gets_a_translation_check(events, claims, snapshots):
    verdict = Verifier(events=events, claims=claims, snapshots=snapshots).check(claims[0])

    assert verdict is not None
    langs = [r["lang"] for r in claims[0]["renderings"] if r["lang"] != "en"]
    got = [item["lang"] for item in verdict["checks"] if item["check"] == "translation_fidelity"]
    assert got == langs


def test_every_rejected_eval_verdict_has_a_non_empty_hint(eval_manifest, snapshots):
    provider = FixtureProvider()
    report = evaluate_manifest(
        eval_manifest, snapshots=snapshots, llm_factory=lambda: fixture_llm(provider)
    )

    rejected = [v for v in report["verdicts"] if v["status"] == "rejected"]
    assert rejected
    for verdict in rejected:
        assert verdict["rewrite_hint"]
        assert len(verdict["rewrite_hint"]) <= 300


def test_hint_templates_cover_every_failure_code():
    for code in set(validate.CORRUPTION_OPERATORS.values()):
        assert code in HINT_TEMPLATES
        assert hint_for(code) == HINT_TEMPLATES[code]
    assert hint_for("a_code_without_a_template") == FALLBACK_HINT


def test_judge_deployment_differs_from_the_narrator():
    client = fixture_llm()
    assert client.models["judge"] != client.models["narrator"]


def test_rejected_claim_keeps_specific_attribution_hint(events, claims, snapshots, labels):
    corrupted = copy.deepcopy(next(x for x in labels if x["label_id"] == "lb_0000006"))
    verdict = Verifier(
        events=events,
        claims=claims + [corrupted["claim"]],
        snapshots=snapshots,
        llm=fixture_llm(),
    ).check(corrupted["claim"])

    assert verdict is not None
    assert "wrong player" in verdict["rewrite_hint"]
