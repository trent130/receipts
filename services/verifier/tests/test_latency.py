from __future__ import annotations

import copy

from verifier.bench import DETERMINISTIC_BUDGET_MS, JUDGED_BUDGET_MS, median_check_ms

from .helpers import fixture_llm


def test_deterministic_path_meets_its_latency_budget(events, claims, snapshots):
    elapsed = median_check_ms(
        events=events, claims=claims, snapshots=snapshots, claim=claims[1]
    )

    assert elapsed < DETERMINISTIC_BUDGET_MS


def test_judged_path_meets_its_latency_budget(events, claims, snapshots, labels):
    claim = copy.deepcopy(next(x for x in labels if x["label_id"] == "lb_0000011")["claim"])
    elapsed = median_check_ms(
        events=events,
        claims=claims + [claim],
        snapshots=snapshots,
        claim=claim,
        llm_factory=fixture_llm,
    )

    assert elapsed < JUDGED_BUDGET_MS
