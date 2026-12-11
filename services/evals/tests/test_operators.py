from __future__ import annotations

import copy
import json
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
        ("shift_window", 2),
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
    changed_keys = {
        key for key, value in claim["assertion"].items() if augmented["assertion"].get(key) != value
    }
    assert changed_keys == ({"relation"} if operator == "flip_comparison" else {"direction"})
    assert augmented["evidence"] == claim["evidence"]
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


_PAYLOAD_FIELDS = ("assertion", "evidence", "depends_on", "as_of_seq", "renderings", "salience")

# operator -> (payload fields that must change, payload fields that may change)
_EXPECTED_CHANGES: dict[str, tuple[set[str], set[str]]] = {
    "swap_player": ({"assertion"}, {"assertion", "renderings"}),
    "swap_team": ({"assertion"}, {"assertion", "renderings"}),
    "shift_window": ({"assertion"}, {"assertion"}),
    "perturb_value": ({"assertion", "renderings"}, {"assertion", "renderings"}),
    "flip_comparison": ({"assertion"}, {"assertion", "renderings"}),
    "flip_trend": ({"assertion"}, {"assertion", "renderings"}),
    "drop_primary_evidence": ({"evidence"}, {"evidence"}),
    "redirect_evidence": ({"evidence"}, {"evidence"}),
    "fabricate_evidence_id": ({"evidence"}, {"evidence"}),
    "cite_future_event": ({"evidence"}, {"evidence"}),
    "invent_causal_link": (
        {"assertion", "evidence", "depends_on", "renderings"},
        {"assertion", "evidence", "depends_on", "as_of_seq", "renderings"},
    ),
    "reverse_causal_order": (
        {"assertion", "depends_on", "renderings"},
        {"assertion", "depends_on", "renderings"},
    ),
    "embellish_rendering": ({"renderings"}, {"renderings"}),
    "contradict_rendering": ({"renderings"}, {"renderings"}),
    "drift_translation": ({"renderings"}, {"renderings"}),
}


@pytest.mark.parametrize(
    ("operator", "base_index"),
    [
        ("swap_player", 1),
        ("swap_team", 2),
        ("shift_window", 2),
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
def test_each_operator_changes_only_its_own_payload(
    operator: str,
    base_index: int,
    fixture_stream: list[dict],
    fixture_claims: list[dict],
) -> None:
    claim = fixture_claims[base_index]
    result = apply_operator(
        operator, claim, EvalContext(fixture_stream, siblings=fixture_claims), random.Random(7)
    )
    assert not isinstance(result, Skip)
    changed, _ = result
    required, allowed = _EXPECTED_CHANGES[operator]
    actual = {name for name in _PAYLOAD_FIELDS if changed.get(name) != claim.get(name)}
    assert required <= actual
    assert actual <= allowed


def test_swap_player_changes_only_the_subject(
    fixture_stream: list[dict], fixture_claims: list[dict]
) -> None:
    claim = copy.deepcopy(fixture_claims[1])
    changed, _ = apply_operator(
        "swap_player", claim, EvalContext(fixture_stream, siblings=fixture_claims), random.Random(4)
    )
    old, new = claim["assertion"], changed["assertion"]
    assert new["subject"]["entity_type"] == old["subject"]["entity_type"]
    assert new["subject"]["entity_id"] != old["subject"]["entity_id"]
    assert {k: v for k, v in new.items() if k != "subject"} == {
        k: v for k, v in old.items() if k != "subject"
    }


def test_shift_window_changes_only_the_window(
    fixture_stream: list[dict], fixture_claims: list[dict]
) -> None:
    claim = copy.deepcopy(fixture_claims[2])
    changed, _ = apply_operator(
        "shift_window",
        claim,
        EvalContext(fixture_stream, siblings=fixture_claims),
        random.Random(7),
    )
    old, new = claim["assertion"], changed["assertion"]
    assert new["window"] != old["window"]
    assert {k: v for k, v in new.items() if k != "window"} == {
        k: v for k, v in old.items() if k != "window"
    }


def test_perturb_value_changes_only_the_value(
    fixture_stream: list[dict], fixture_claims: list[dict]
) -> None:
    claim = copy.deepcopy(fixture_claims[0])
    changed, _ = apply_operator(
        "perturb_value",
        claim,
        EvalContext(fixture_stream, siblings=fixture_claims),
        random.Random(7),
    )
    old, new = claim["assertion"], changed["assertion"]
    assert new["value"] != old["value"]
    assert abs(new["value"] - old["value"]) > old["tolerance"]
    assert {k: v for k, v in new.items() if k != "value"} == {
        k: v for k, v in old.items() if k != "value"
    }


def test_rendering_operators_leave_the_claim_meaning_alone(
    fixture_stream: list[dict], fixture_claims: list[dict]
) -> None:
    claim = copy.deepcopy(fixture_claims[1])
    context = EvalContext(fixture_stream, siblings=fixture_claims)
    for operator in ("embellish_rendering", "contradict_rendering"):
        changed, _ = apply_operator(operator, claim, context, random.Random(5))
        assert changed["assertion"] == claim["assertion"]
        assert changed["evidence"] == claim["evidence"]
        assert changed["renderings"] != claim["renderings"]

    translated = copy.deepcopy(claim)
    translated["renderings"].append(
        {
            "lang": "sw",
            "text": "Mpira ulichezwa 12 mara.",
            "origin": "translated",
            "human_reviewed": False,
        }
    )
    changed, _ = apply_operator("drift_translation", translated, context, random.Random(5))
    english = next(r for r in changed["renderings"] if r["lang"] == "en")
    base_english = next(r for r in translated["renderings"] if r["lang"] == "en")
    assert english == base_english
    assert next(r for r in changed["renderings"] if r["lang"] == "sw") != next(
        r for r in translated["renderings"] if r["lang"] == "sw"
    )


def test_operators_stay_valid_on_generator_output(fixture_claims: list[dict]) -> None:
    """The generator's golden stream is real upstream output, not a hand fixture."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[3]
    path = root / "tests" / "golden" / "demo-20min.jsonl"
    events = [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    context = EvalContext(events, siblings=fixture_claims)
    for claim in fixture_claims:
        for operator in OPERATORS:
            result = apply_operator(operator, copy.deepcopy(claim), context, random.Random(11))
            if isinstance(result, Skip):
                assert result.reason
                continue
            changed, detail = result
            assert detail
            assert contracts.validate_claim(changed) == []
            assert changed != claim


def test_inapplicable_operators_skip_explicitly(
    fixture_stream: list[dict], fixture_claims: list[dict]
) -> None:
    event_claim = fixture_claims[0]
    context = EvalContext(fixture_stream, siblings=fixture_claims)
    for operator in ("flip_trend", "flip_comparison", "reverse_causal_order"):
        result = apply_operator(operator, event_claim, context, random.Random(1))
        assert isinstance(result, Skip)
        assert result.reason

    english_only = copy.deepcopy(fixture_claims[1])
    english_only["renderings"] = [r for r in english_only["renderings"] if r["lang"] == "en"]
    assert isinstance(
        apply_operator("drift_translation", english_only, context, random.Random(1)), Skip
    )

    single_evidence = copy.deepcopy(fixture_claims[0])
    single_evidence["evidence"] = single_evidence["evidence"][:1]
    assert isinstance(
        apply_operator("drop_primary_evidence", single_evidence, context, random.Random(1)),
        Skip,
    )

    assert isinstance(
        apply_operator(
            "invent_causal_link", fixture_claims[0], EvalContext(fixture_stream), random.Random(1)
        ),
        Skip,
    )


def test_no_op_is_rejected(
    monkeypatch: pytest.MonkeyPatch, fixture_stream: list[dict], fixture_claims: list[dict]
) -> None:
    monkeypatch.setitem(
        OPERATORS, "noop", lambda claim, context, rng: (copy.deepcopy(claim), "pretend change")
    )
    with pytest.raises(ValueError, match="no-op"):
        apply_operator("noop", fixture_claims[0], EvalContext(fixture_stream), random.Random(1))
