"""Rate metrics and deterministic Wilson confidence intervals."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class RateResult:
    numerator: int
    denominator: int
    value: float


@dataclass(frozen=True, slots=True)
class Aggregate:
    catch_rate: RateResult
    false_reject_rate: RateResult
    precision: RateResult
    attribution: RateResult
    rewrite: RateResult
    catch_interval: tuple[float, float]
    false_reject_interval: tuple[float, float]

    @property
    def count(self) -> int:
        return self.catch_rate.denominator + self.false_reject_rate.denominator


def _rate(num: int, den: int, *, zero: float = 0.0) -> RateResult:
    return RateResult(num, den, zero if den == 0 else num / den)


def catch_rate(rejected: int, expected_rejected: int) -> RateResult:
    return _rate(rejected, expected_rejected)


def false_reject_rate(rejected: int, expected_verified: int) -> RateResult:
    return _rate(rejected, expected_verified)


def precision(true_positive: int, observed_rejected: int) -> RateResult:
    return _rate(true_positive, observed_rejected)


def rewrite_success(results: list[bool]) -> RateResult:
    return _rate(sum(results), len(results))


def attribution_accuracy(outcomes: list[dict[str, Any]], primary_code: str) -> RateResult:
    caught = [
        row for row in outcomes if row["expected"] == "rejected" and row["observed"] == "rejected"
    ]
    hits = sum(primary_code in row.get("codes", []) for row in caught)
    return _rate(hits, len(caught))


def wilson_interval(
    successes: int,
    trials: int,
    z: float = 1.959963984540054,
) -> tuple[float, float]:
    if trials == 0:
        return 0.0, 0.0
    p = successes / trials
    denominator = 1 + z * z / trials
    center = (p + z * z / (2 * trials)) / denominator
    width = z * math.sqrt(p * (1 - p) / trials + z * z / (4 * trials * trials)) / denominator
    return max(0.0, center - width), min(1.0, center + width)


def _aggregate(rows: list[dict[str, Any]]) -> Aggregate:
    rejected = [row for row in rows if row["expected"] == "rejected"]
    verified = [row for row in rows if row["expected"] == "verified"]
    caught = [row for row in rejected if row["observed"] == "rejected"]
    false_reject = [row for row in verified if row["observed"] == "rejected"]
    observed_reject = caught + false_reject
    rewrites = [bool(row["rewrite"]) for row in rejected if row.get("rewrite") is not None]
    true_primary = 0
    for row in caught:
        expected = row.get("expected_codes") or row.get("codes") or []
        primary = expected[0] if expected else None
        if primary and primary in row.get("codes", []):
            true_primary += 1
    return Aggregate(
        catch_rate=catch_rate(len(caught), len(rejected)),
        false_reject_rate=false_reject_rate(len(false_reject), len(verified)),
        precision=precision(len(caught), len(observed_reject)),
        attribution=_rate(true_primary, len(caught)),
        rewrite=rewrite_success(rewrites),
        catch_interval=wilson_interval(len(caught), len(rejected)),
        false_reject_interval=wilson_interval(len(false_reject), len(verified)),
    )


def aggregate_metrics(rows: list[dict[str, Any]], split: str) -> dict[str, dict[str, Aggregate]]:
    selected = [row for row in rows if row.get("split") == split]
    return {
        "overall": {"overall": _aggregate(selected)},
        "operator": {
            operator: {"overall": _aggregate(group)}
            for operator, group in _groups(selected, "operator").items()
        },
        "difficulty": {
            "overall": {
                difficulty: _aggregate(group)
                for difficulty, group in _groups(selected, "difficulty").items()
            },
        },
        "matrix": {
            (operator, difficulty): _aggregate(group)
            for (operator, difficulty), group in _matrix(selected).items()
        },
    }


def _groups(rows: list[dict[str, Any]], key: str) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(row[key], []).append(row)
    return grouped


def _matrix(
    rows: list[dict[str, Any]],
) -> dict[tuple[str, str], list[dict[str, Any]]]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault((row["operator"], row["difficulty"]), []).append(row)
    return grouped
