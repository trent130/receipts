from __future__ import annotations

import copy

import validate as contracts
from evals.audit import attribution_errors, check_attribution
from evals.builder import BuilderConfig, build_eval_set
from evals.fixture_set import bootstrap_fixture_sources, clone_stream


def _built_set(tmp_path, fixture_stream):
    streams = {
        "ngt-ald-dev01": clone_stream(fixture_stream, "ngt-ald-dev01"),
        "ngt-ald-test01": clone_stream(fixture_stream, "ngt-ald-test01"),
    }
    sources = bootstrap_fixture_sources(
        streams, clean_per_match={"ngt-ald-dev01": 8, "ngt-ald-test01": 8}
    )
    return build_eval_set(
        tmp_path / "set",
        streams=streams,
        clean_claims=sources,
        config=BuilderConfig(seed=17, enforce_minimums=False, max_per_operator=5),
    )


def test_attribution_audit_passes_on_a_built_set(tmp_path, fixture_stream) -> None:
    root = _built_set(tmp_path, fixture_stream)
    assert check_attribution(root / "manifest.json") == []


def test_attribution_audit_catches_both_mislabels(tmp_path, fixture_stream) -> None:
    root = _built_set(tmp_path, fixture_stream)
    _manifest, labels, streams, errors = contracts.load_eval_set(root / "manifest.json")
    assert errors == []

    future = next(
        label
        for label in labels
        if label["origin"] == "generated_corrupted"
        and label["corruption"]["operator"] == "cite_future_event"
    )
    hidden = copy.deepcopy(labels)
    hidden[labels.index(future)]["expected"]["failure_codes"] = ["wrong_value"]
    hidden[labels.index(future)]["expected"]["failed_checks"] = ["assertion_numeric_match"]
    seen_errors = attribution_errors(hidden, streams)
    assert any(
        "does not expect future_leak" in error and "sees it" in error for error in seen_errors
    )

    innocent = next(
        label
        for label in labels
        if label["origin"] == "generated_corrupted"
        and label["corruption"]["operator"] == "perturb_value"
    )
    invented = copy.deepcopy(labels)
    invented[labels.index(innocent)]["expected"]["failure_codes"] = ["future_leak"]
    invented[labels.index(innocent)]["expected"]["failed_checks"] = ["evidence_within_as_of"]
    missing_errors = attribution_errors(invented, streams)
    assert any(
        "expects future_leak" in error and "does not see it" in error for error in missing_errors
    )
