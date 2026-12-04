from __future__ import annotations

import copy
import random

import pytest
import validate as contracts
from evals.mutator.context import EvalContext
from evals.mutator.operators import OPERATORS, Skip, apply_operator


def _comparison_claim() -> dict:
    return {
        "schema_version": "1.0.0",
        "claim_id": "cl_0000201",
        "match_id": "ngt-ald-demo01",
        "as_of_seq": 15,
        "produced_by": {
            "agent": "narrator",
            "run_id": "run_compare01",
            "agent_version": "0.1.0",
        },
        "assertion": {
            "kind": "metric_comparison",
            "metric": "xg",
            "window": {"from_ms": 0, "to_ms": 20500},
            "left": {"entity_type": "team", "entity_id": "t_ngt"},
            "right": {"entity_type": "team", "entity_id": "t_ald"},
            "relation": "greater",
        },
        "evidence": [{"kind": "event", "event_id": "ev_0000015", "role": "primary"}],
        "depends_on": [],
        "renderings": [
            {
                "lang": "en",
                "text": "Northgate had greater xG than Aldermoor.",
                "origin": "authored",
                "human_reviewed": False,
            },
            {
                "lang": "sw",
                "text": "Northgate ilikuwa na xG kubwa kuliko Aldermoor.",
                "origin": "translated",
                "human_reviewed": False,
            },
        ],
        "salience": 0.6,
    }


def _trend_claim() -> dict:
    return {
        "schema_version": "1.0.0",
        "claim_id": "cl_0000202",
        "match_id": "ngt-ald-demo01",
        "as_of_seq": 15,
        "produced_by": {
            "agent": "narrator",
            "run_id": "run_trend0001",
            "agent_version": "0.1.0",
        },
        "assertion": {
            "kind": "metric_trend",
            "subject": {"entity_type": "team", "entity_id": "t_ngt"},
            "metric": "possession_pct",
            "baseline_window": {"from_ms": 0, "to_ms": 5000},
            "comparison_window": {"from_ms": 5000, "to_ms": 10000},
            "direction": "increase",
        },
        "evidence": [{"kind": "event", "event_id": "ev_0000009", "role": "primary"}],
        "depends_on": [],
        "renderings": [
            {
                "lang": "en",
                "text": "Northgate's possession increased from 0 to 1.",
                "origin": "authored",
                "human_reviewed": False,
            },
            {
                "lang": "sw",
                "text": "Miliki ya Northgate iliongezeka kutoka 0 hadi 1.",
                "origin": "translated",
                "human_reviewed": False,
            },
        ],
        "salience": 0.61,
    }


def test_operator_registry_matches_contract() -> None:
    assert set(OPERATORS) == set(contracts.CORRUPTION_OPERATORS)


@pytest.mark.parametrize(
    ("operator", "base_index"),
    [
        ("swap_player", 1),
        ("swap_team", 2),
        ("shift_window", 0),
        ("perturb_value", 0),
        ("drop_primary_evidence", 2),
        ("redirect_evidence", 1),
        ("fabricate_evidence_id", 1),
        ("cite_future_event", 1),
        ("invent_causal_link", 0),
        ("reverse_causal_order", 3),
        ("embellish_rendering", 1),
        ("contradict_rendering", 1),
        ("drift_translation", 0),
    ],
)
def test_operators_are_deterministic_and_schema_valid(
    operator: str,
    base_index: int,
    fixture_stream: list[dict],
    fixture_claims: list[dict],
) -> None:
    context = EvalContext(fixture_stream, siblings=fixture_claims)
    first = apply_operator(operator, fixture_claims[base_index], context, random.Random(7))
    second = apply_operator(operator, fixture_claims[base_index], context, random.Random(7))
    assert not isinstance(first, Skip)
    assert not isinstance(second, Skip)
    augmented_first, first_detail = first
    augmented_second, second_detail = second
    assert augmented_first == augmented_second
    assert first_detail == second_detail
    assert augmented_first["claim_id"] != fixture_claims[base_index]["claim_id"]
    assert contracts.validate_claim(augmented_first) == []


@pytest.mark.parametrize("operator", ["flip_comparison", "flip_trend"])
def test_relation_operators_are_deterministic(operator: str, fixture_stream: list[dict]) -> None:
    claim = _comparison_claim() if operator == "flip_comparison" else _trend_claim()
    context = EvalContext(fixture_stream, siblings=[claim])
    result = apply_operator(operator, claim, context, random.Random(3))
    assert not isinstance(result, Skip)
    augmented, detail = result
    assert augmented["claim_id"] != claim["claim_id"]
    assert augmented["assertion"] != claim["assertion"]
    assert detail
    assert contracts.validate_claim(augmented) == []


def test_inapplicable_operator_returns_explicit_skip(
    fixture_stream: list[dict], fixture_claims: list[dict]
) -> None:
    result = apply_operator(
        "flip_trend", fixture_claims[0], EvalContext(fixture_stream), random.Random(1)
    )
    assert isinstance(result, Skip)
    assert result.reason


def test_swap_player_updates_subject_and_rendering_only(
    fixture_stream: list[dict], fixture_claims: list[dict]
) -> None:
    original = copy.deepcopy(fixture_claims[1])
    result = apply_operator("swap_player", original, EvalContext(fixture_stream), random.Random(4))
    assert not isinstance(result, Skip)
    augmented, _ = result
    assert augmented["assertion"]["subject"] != original["assertion"]["subject"]
    assert augmented["evidence"] == original["evidence"]
    assert augmented["assertion"]["window"] == original["assertion"]["window"]
    assert augmented["renderings"] != original["renderings"]


def test_unknown_operator_fails_closed(
    fixture_stream: list[dict], fixture_claims: list[dict]
) -> None:
    with pytest.raises(ValueError, match="unknown corruption operator"):
        apply_operator(
            "not-an-operator",
            fixture_claims[0],
            EvalContext(fixture_stream),
            random.Random(1),
        )
