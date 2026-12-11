from __future__ import annotations

import pytest
from evals.metrics import (
    RateResult,
    aggregate_metrics,
    attribution_accuracy,
    catch_rate,
    false_reject_rate,
    precision,
    rewrite_success,
    wilson_interval,
)


def test_rate_formulas_and_wilson_interval() -> None:
    assert catch_rate(3, 4) == RateResult(3, 4, 0.75)
    assert false_reject_rate(1, 4) == RateResult(1, 4, 0.25)
    assert precision(3, 4) == RateResult(3, 4, 0.75)
    assert catch_rate(0, 0) == RateResult(0, 0, 0.0)
    assert false_reject_rate(0, 0) == RateResult(0, 0, 0.0)
    lower, upper = wilson_interval(5, 10)
    assert 0.23 < lower < 0.24
    assert 0.76 < upper < 0.77
    assert wilson_interval(0, 0) == (0.0, 0.0)


def test_attribution_and_rewrite_denominators() -> None:
    outcomes = [
        {"expected": "rejected", "observed": "rejected", "codes": ["wrong_value"]},
        {"expected": "rejected", "observed": "rejected", "codes": ["future_leak"]},
        {"expected": "rejected", "observed": "verified", "codes": []},
        {"expected": "verified", "observed": "rejected", "codes": ["wrong_value"]},
    ]
    assert attribution_accuracy(outcomes, "wrong_value") == RateResult(1, 2, 0.5)
    rewrites = [True, False, True]
    assert rewrite_success(rewrites) == RateResult(2, 3, pytest.approx(2 / 3))


def test_aggregate_metrics_by_operator_difficulty_and_overall() -> None:
    rows = [
        {
            "split": "test",
            "operator": "perturb_value",
            "difficulty": "obvious",
            "expected": "rejected",
            "observed": "rejected",
            "codes": ["wrong_value"],
            "rewrite": True,
        },
        {
            "split": "test",
            "operator": "perturb_value",
            "difficulty": "subtle",
            "expected": "verified",
            "observed": "verified",
            "codes": [],
            "rewrite": None,
        },
        {
            "split": "dev",
            "operator": "overall",
            "difficulty": "overall",
            "expected": "verified",
            "observed": "rejected",
            "codes": ["rendering_adds_detail"],
            "rewrite": None,
        },
    ]
    aggregate = aggregate_metrics(rows, "test")
    assert aggregate["overall"]["overall"].count == 2
    assert aggregate["operator"]["perturb_value"]["overall"].count == 2
    assert aggregate["difficulty"]["overall"]["obvious"].count == 1
    assert aggregate["matrix"][("perturb_value", "obvious")].catch_rate == RateResult(1, 1, 1.0)
