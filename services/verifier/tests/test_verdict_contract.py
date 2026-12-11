from __future__ import annotations

import copy

import pytest
import stats_ref
import validate
from verifier import RewriteLimitReached, Verifier
from verifier.eval import evaluate_manifest
from verifier.hints import FALLBACK_HINT, HINT_TEMPLATES, hint_for
from verifier.judge import Judge
from verifier.service import VERIFIER_VERSION

from receipts_common.store.memory import MemoryStore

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


def test_only_applicable_checks_are_listed(events, claims, snapshots):
    """1.2 lists applicable checks; the verdict contract caps checks at 16 (F2)."""
    verifier = Verifier(events=events, claims=claims, snapshots=snapshots, llm=fixture_llm())
    for claim in claims:
        verdict = verifier.check(claim)
        assert verdict is not None
        kind = claim["assertion"]["kind"]
        statuses = {
            name: status
            for name, status in verdict_checks(verdict).items()
            if name != "translation_fidelity"
        }
        expected = {
            "evidence_resolves",
            "evidence_within_as_of",
            "rendering_entails_assertion",
        }
        if kind != "causal_explanation":
            expected.add("evidence_supports_assertion")
        if kind in NUMERIC_KINDS:
            expected.add("assertion_numeric_match")
        if kind == "causal_explanation":
            expected |= {"causal_precedence", "causal_plausibility"}
        assert set(statuses) == expected
        assert "skipped" not in statuses.values()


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


def test_metric_comparison_observed_stays_a_verdict_scalar(demo_events):
    """C1: both recomputed sides are reported as one scalar, never an invalid list."""
    events = demo_events
    as_of = 1217  # the demo cut's first lead-change claim (cl_0000005)
    as_of_time = max(event["match_time_ms"] for event in events if event["seq"] <= as_of)
    teams = [team["team_id"] for team in events[0]["payload"]["teams"]]
    goals = {team: 0 for team in teams}
    for event in events:
        if (
            event["seq"] <= as_of
            and event["type"] == "shot"
            and event["payload"].get("outcome") == "goal"
        ):
            goals[event["team_id"]] += 1
    leader = max(teams, key=lambda team: (goals[team], team))
    trailer = next(team for team in teams if team != leader)
    names = {team["team_id"]: team["name"] for team in events[0]["payload"]["teams"]}
    claim = {
        "schema_version": "1.0.0",
        "claim_id": "cl_0000901",
        "match_id": events[0]["match_id"],
        "as_of_seq": as_of,
        "produced_by": {"agent": "analyst", "run_id": "run_c1", "agent_version": "0.1.0"},
        "assertion": {
            "kind": "metric_comparison",
            "metric": "goals",
            "window": {"from_ms": 0, "to_ms": as_of_time},
            "left": {"entity_type": "team", "entity_id": leader},
            "right": {"entity_type": "team", "entity_id": trailer},
            "relation": "greater",
            # margin_min is inclusive, so the exact-margin lead now verifies;
            # keep a margin the lead cannot meet to exercise the C1 failure path.
            "margin_min": 2,
        },
        "evidence": [{"kind": "seq_range", "from_seq": 1, "to_seq": as_of, "role": "primary"}],
        "depends_on": [],
        "renderings": [
            {
                "lang": "en",
                "text": (
                    f"{names[leader]} now lead {names[trailer]} "
                    f"{goals[leader]}-{goals[trailer]}."
                ),
                "origin": "authored",
                "human_reviewed": False,
            }
        ],
        "salience": 0.88,
    }

    verdict = Verifier(events=events, claims=[claim]).check(claim)

    assert verdict is not None
    assert validate.validate_verdict(verdict) == []
    check = next(item for item in verdict["checks"] if item["check"] == "assertion_numeric_match")
    assert check["status"] == "fail"
    assert check["observed"] == f"{float(goals[leader])} vs {float(goals[trailer])}"
    assert check["detail"]


def test_judge_deployment_differs_from_the_narrator():
    client = fixture_llm()
    assert client.models["judge"] != client.models["narrator"]


def test_claim_with_twelve_renderings_gets_a_valid_verdict(events, claims, snapshots):
    """F2: the claim contract allows 12 renderings; the verdict caps checks at 16."""
    claim = copy.deepcopy(claims[1])
    claim["claim_id"] = "cl_0000910"
    base = claim["renderings"][0]
    claim["renderings"] = [base] + [
        {"lang": lang, "text": base["text"], "origin": "translated", "human_reviewed": False}
        for lang in ["sw", "fr", "de", "es", "it", "pt", "nl", "ja", "ko", "zh", "ar"]
    ]
    assert validate.validate_claim(claim) == []

    verdict = Verifier(events=events, claims=[claim], snapshots=snapshots).check(claim)

    assert verdict is not None
    assert validate.validate_verdict(verdict) == []
    assert len(verdict["checks"]) <= 16


def test_judge_refuses_the_narrator_deployment():
    """F8 guard: 'a different deployment from the Narrator' is enforced in-lane."""
    client = fixture_llm()
    client.models["judge"] = client.models["narrator"]

    with pytest.raises(ValueError, match="different deployment"):
        Judge(client)


def test_attempt_limit_refuses_an_eleventh_verdict(events, claims, snapshots):
    """F13: attempts are capped at the contract maximum instead of being reused."""
    store = MemoryStore()
    verifier = Verifier(events=events, claims=claims, snapshots=snapshots, store=store)
    first = verifier.check(claims[3])
    tenth = copy.deepcopy(first)
    tenth["attempt"] = 10
    tenth["verdict_id"] = "vd_0000010"
    store.append("verdicts", tenth)

    with pytest.raises(RewriteLimitReached):
        verifier.check(claims[4])


def test_attempt_counts_recorded_verdicts_without_a_store(events, claims, snapshots):
    """F13: design says attempt = 1 + recorded verdicts, store or not."""
    verifier = Verifier(events=events, claims=claims, snapshots=snapshots)

    assert verifier.check(claims[3])["attempt"] == 1
    assert verifier.check(claims[4])["attempt"] == 2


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
