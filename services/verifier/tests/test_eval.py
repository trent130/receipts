from __future__ import annotations

from verifier.eval import evaluate_manifest

from .helpers import FixtureProvider, fixture_llm


def test_example_eval_set_meets_deterministic_and_clean_gates(eval_manifest, snapshots):
    provider = FixtureProvider()

    report = evaluate_manifest(
        eval_manifest,
        snapshots=snapshots,
        llm_factory=lambda: fixture_llm(provider),
    )

    assert report["gates"]["deterministic_catch_rate"] == 1.0
    assert report["gates"]["clean_false_reject_rate"] == 0.0
    assert report["counts"]["pending"] == 0
    assert report["counts"]["mismatched"] == 0
    assert report["judge_class"] == {"caught": 2, "total": 2}
    verdict_ids = [verdict["verdict_id"] for verdict in report["verdicts"]]
    assert len(verdict_ids) == len(set(verdict_ids))


def test_eval_without_a_judge_still_meets_the_deterministic_gates(eval_manifest, snapshots):
    report = evaluate_manifest(eval_manifest, snapshots=snapshots, llm_factory=None)

    assert report["gates"]["deterministic_catch_rate"] == 1.0
    assert report["gates"]["clean_false_reject_rate"] == 0.0
    assert report["counts"]["pending"] == 0
    # One drift label is still caught by the deterministic number pre-pass; wording is not.
    assert report["judge_class"] == {"caught": 1, "total": 2}
    assert report["counts"]["mismatched"] == 2
