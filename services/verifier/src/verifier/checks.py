"""Deterministic evidence and numeric checks."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import stats_ref


def attribution_code(
    candidates: list[tuple[dict, str]],
    event_type: str,
    *,
    event_type_known: bool = True,
    wrong_player: bool = False,
    wrong_team: bool = False,
    wrong_time: bool = False,
    wrong_value: bool = False,
    context_only: bool = False,
) -> str:
    """Apply the attribution precedence from the Verifier design."""
    if not event_type_known:
        return "evidence_irrelevant"
    if wrong_player:
        return "wrong_player"
    if wrong_team:
        return "wrong_team"
    if wrong_time:
        return "wrong_time_window"
    if wrong_value:
        return "wrong_value"
    return "missing_evidence" if context_only else "evidence_irrelevant"


def satisfies(assertion: Mapping, observed: float) -> bool:
    op = assertion["op"]
    expected = float(assertion["value"])
    eps = 1e-9
    tolerance = float(assertion.get("tolerance", 0.0))
    return {
        "eq": abs(observed - expected) <= eps,
        "approx": abs(observed - expected) <= tolerance + eps,
        "gt": observed > expected,
        "gte": observed >= expected - eps,
        "lt": observed < expected,
        "lte": observed <= expected + eps,
    }[op]


def numeric_result(
    events: list[dict],
    assertion: Mapping,
    as_of_seq: int,
) -> tuple[bool, Any, str | None]:
    """Recompute a numeric assertion through the frozen reference engine."""
    context = stats_ref.StatsContext(events, as_of_seq)
    kind = assertion["kind"]
    if kind == "metric_value":
        value = context.metric(assertion["subject"], assertion["metric"], assertion["window"])
        if value is None:
            return False, None, f"{assertion['metric']} is undefined in this window"
        if not satisfies(assertion, value):
            return (
                False,
                value,
                (
                    f"recomputed {assertion['metric']} is {value}, claim says "
                    f"{assertion['op']} {assertion['value']}"
                ),
            )
        return True, value, None
    if kind == "metric_comparison":
        left = context.metric(assertion["left"], assertion["metric"], assertion["window"])
        right = context.metric(assertion["right"], assertion["metric"], assertion["window"])
        if left is None or right is None:
            return False, None, f"{assertion['metric']} is undefined in this window"
        # margin_min is an inclusive minimum margin: a lead of exactly the
        # margin satisfies the claim. greater/less stay directional; only
        # roughly_equal is symmetric.
        margin = float(assertion.get("margin_min", 0.0))
        relation = assertion["relation"]
        ok = {
            "greater": left - right >= margin,
            "less": right - left >= margin,
            "roughly_equal": abs(left - right) <= margin,
        }[relation]
        if not ok:
            return (
                False,
                [left, right],
                (f"recomputed values are {left} and {right}, not {relation} within margin"),
            )
        return True, [left, right], None
    if kind == "metric_trend":
        before = context.metric(
            assertion["subject"], assertion["metric"], assertion["baseline_window"]
        )
        after = context.metric(
            assertion["subject"], assertion["metric"], assertion["comparison_window"]
        )
        if before is None or after is None:
            return False, None, f"{assertion['metric']} is undefined in this window"
        threshold = float(assertion.get("min_relative_change", 0.0))
        denominator = max(abs(before), 1e-9)
        change = (after - before) / denominator
        ok = {
            "increase": change > threshold,
            "decrease": change < -threshold,
            "stable": abs(change) <= threshold,
        }[assertion["direction"]]
        if not ok:
            return (
                False,
                [before, after],
                (f"recomputed trend is {before} to {after}, not {assertion['direction']}"),
            )
        return True, [before, after], None
    raise ValueError(f"not a numeric assertion: {kind}")
