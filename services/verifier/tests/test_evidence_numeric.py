from __future__ import annotations

import copy

import pytest
from verifier import Verifier
from verifier.checks import attribution_code

from .helpers import fixture_llm


@pytest.mark.parametrize(
    ("label_id", "code"),
    [
        ("lb_0000005", "wrong_value"),
        ("lb_0000006", "wrong_player"),
        ("lb_0000007", "wrong_time_window"),
        ("lb_0000008", "future_leak"),
    ],
)
def test_fixture_deterministic_corruptions_are_rejected(
    label_id, code, events, claims, snapshots, labels
):
    label = next(x for x in labels if x["label_id"] == label_id)
    claim = copy.deepcopy(label["claim"])
    verifier = Verifier(
        events=events,
        claims=claims + [claim],
        snapshots=snapshots,
        llm=fixture_llm(),
    )

    verdict = verifier.check(claim)

    assert verdict is not None
    assert verdict["status"] == "rejected"
    assert code in verdict["failure_codes"]
    assert verdict["rewrite_hint"]


def test_fabricated_event_is_not_found(events, claims, snapshots):
    claim = copy.deepcopy(claims[1])
    claim["claim_id"] = "cl_0000201"
    claim["evidence"][0]["event_id"] = "ev_0000099"
    verifier = Verifier(events=events, claims=[claim], snapshots=snapshots, llm=fixture_llm())

    verdict = verifier.check(claim)

    assert verdict is not None
    assert "evidence_not_found" in verdict["failure_codes"]
    assert any(
        c["check"] == "evidence_resolves" and c["status"] == "fail" for c in verdict["checks"]
    )


def test_metric_comparison_and_trend(events, snapshots):
    comparison = {
        "schema_version": "1.0.0",
        "claim_id": "cl_0000202",
        "match_id": "ngt-ald-demo01",
        "as_of_seq": 15,
        "produced_by": {"agent": "analyst", "run_id": "run_test01", "agent_version": "0.1.0"},
        "assertion": {
            "kind": "metric_comparison",
            "metric": "xg",
            "window": {"from_ms": 0, "to_ms": 20500},
            "left": {"entity_type": "team", "entity_id": "t_ngt"},
            "right": {"entity_type": "team", "entity_id": "t_ald"},
            "relation": "greater",
        },
        "evidence": [
            {
                "kind": "metric_snapshot",
                "snapshot_id": "snap_0000001",
                "as_of_seq": 15,
                "role": "primary",
            }
        ],
        "depends_on": [],
        "renderings": [
            {
                "lang": "en",
                "text": "Northgate had more xG than Aldermoor.",
                "origin": "authored",
                "human_reviewed": False,
            }
        ],
        "salience": 0.5,
    }
    trend = copy.deepcopy(comparison)
    trend["claim_id"] = "cl_0000203"
    trend["assertion"] = {
        "kind": "metric_trend",
        "subject": {"entity_type": "team", "entity_id": "t_ngt"},
        "metric": "xg",
        "baseline_window": {"from_ms": 0, "to_ms": 10000},
        "comparison_window": {"from_ms": 10001, "to_ms": 20500},
        "direction": "increase",
    }
    trend["evidence"] = copy.deepcopy(claims_evidence_for_trend())
    verifier = Verifier(
        events=events,
        claims=[comparison, trend],
        snapshots=snapshots,
        llm=fixture_llm(),
    )

    assert verifier.check(comparison)["status"] == "verified"
    assert verifier.check(trend)["status"] == "verified"


def test_undefined_metric_is_rejected_with_specific_hint(events):
    claim = {
        "schema_version": "1.0.0",
        "claim_id": "cl_0000204",
        "match_id": "ngt-ald-demo01",
        "as_of_seq": 3,
        "produced_by": {"agent": "analyst", "run_id": "run_test02", "agent_version": "0.1.0"},
        "assertion": {
            "kind": "metric_value",
            "subject": {"entity_type": "team", "entity_id": "t_ngt"},
            "metric": "pass_accuracy_pct",
            "window": {"from_ms": 0, "to_ms": 0},
            "op": "gt",
            "value": 0,
        },
        "evidence": [{"kind": "event", "event_id": "ev_0000003", "role": "primary"}],
        "depends_on": [],
        "renderings": [
            {
                "lang": "en",
                "text": "Northgate completed passes.",
                "origin": "authored",
                "human_reviewed": False,
            }
        ],
        "salience": 0.2,
    }
    verifier = Verifier(events=events, claims=[claim], llm=fixture_llm())

    verdict = verifier.check(claim)

    assert verdict is not None
    assert "wrong_value" in verdict["failure_codes"]
    assert "undefined in this window" in verdict["rewrite_hint"]


def test_attribution_rules_prefer_the_first_matching_rule():
    assert attribution_code([], "pressure", event_type_known=False) == "evidence_irrelevant"
    assert (
        attribution_code([], "pressure", event_type_known=True, wrong_player=True) == "wrong_player"
    )
    assert attribution_code([], "pressure", event_type_known=True, wrong_time=True) == (
        "wrong_time_window"
    )
    assert attribution_code([], "pressure", context_only=True) == "missing_evidence"


def claims_evidence_for_trend():
    return [
        {"kind": "event", "event_id": "ev_0000004", "role": "primary"},
        {"kind": "event", "event_id": "ev_0000015", "role": "primary"},
    ]
