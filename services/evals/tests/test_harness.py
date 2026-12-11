from __future__ import annotations

import copy
from dataclasses import dataclass

import pytest
from evals.harness import (
    FakeVerificationImpossible,
    VerifierAdapter,
    VersionRequired,
    import_rewriter,
    import_verifier,
    run_harness,
)
from evals.testing import ScriptedRewriter


@dataclass
class ScriptedVerifier:
    version: str = "9.8.7"

    def __call__(self, claim: dict, events: list[dict]) -> dict:
        status = "verified"
        codes: list[str] = []
        checks = [{"check": "evidence_resolves", "status": "pass"}]
        if claim["claim_id"] in {"cl_0000002", "cl_0000003"}:
            status = "rejected"
            codes = ["rendering_adds_detail"]
            checks = [{"check": "rendering_entails_assertion", "status": "fail"}]
        return {
            "schema_version": "1.0.0",
            "verdict_id": f"vd_{int(claim['claim_id'].removeprefix('cl_')) % 9_999_999:07d}",
            "claim_id": claim["claim_id"],
            "match_id": claim["match_id"],
            "attempt": 1,
            "verifier": {
                "version": self.version,
                "stats_engine_version": "0.1.0",
                "judge_deployment": None,
            },
            "status": status,
            "checks": checks,
            "failure_codes": codes,
            "latency_ms": 1,
        }


@dataclass
class RecordingRewriter:
    calls: int = 0

    def __call__(self, claim: dict) -> dict:
        self.calls += 1
        rewritten = copy.deepcopy(claim)
        rewritten["claim_id"] = f"cl_{self.calls + 500:07d}"
        rewritten["supersedes"] = claim["claim_id"]
        return rewritten


def test_fake_verifier_confusion_matrix_and_failure_listing(tmp_path, contract_root) -> None:
    manifest = contract_root / "examples" / "eval" / "manifest.json"
    run = run_harness(
        manifest,
        ScriptedVerifier(),
        split="test",
        verifier_version="9.8.7",
    )
    assert run.set_version == "0.1.0"
    assert run.verifier_version == "9.8.7"
    assert run.failures
    failure = next(item for item in run.failures if item.claim_id == "cl_0000003")
    assert failure.expected == {"status": "verified"}
    assert failure.observed["status"] == "rejected"
    assert failure.claim["claim_id"] == "cl_0000003"


def test_harness_is_reproducible(tmp_path, contract_root) -> None:
    manifest = contract_root / "examples" / "eval" / "manifest.json"
    first = run_harness(manifest, ScriptedVerifier(), split="dev")
    second = run_harness(manifest, ScriptedVerifier(), split="dev")
    assert first.to_dict() == second.to_dict()


def test_test_split_requires_versions(contract_root, monkeypatch) -> None:
    manifest = contract_root / "examples" / "eval" / "manifest.json"
    with pytest.raises(VersionRequired, match="verifier version"):
        run_harness(manifest, ScriptedVerifier(), split="test", verifier_version=None)

    # require_set_version=False skips only the (schema-guaranteed) set version check.
    run = run_harness(
        manifest,
        ScriptedVerifier(),
        split="test",
        verifier_version="9.8.7",
        require_set_version=False,
    )
    assert run.set_version == "0.1.0"

    import evals.harness as harness_module

    real_load = harness_module.contracts.load_eval_set

    def without_set_version(path):
        loaded, labels, streams, errors = real_load(path)
        return (
            {key: value for key, value in loaded.items() if key != "set_version"},
            labels,
            streams,
            errors,
        )

    monkeypatch.setattr(harness_module.contracts, "load_eval_set", without_set_version)
    with pytest.raises(VersionRequired, match="set_version"):
        run_harness(manifest, ScriptedVerifier(), split="test", verifier_version="9.8.7")


def test_rewrite_success_stops_after_three_attempts(contract_root) -> None:
    manifest = contract_root / "examples" / "eval" / "manifest.json"
    run = run_harness(
        manifest,
        ScriptedVerifier(),
        split="dev",
        verifier_version="9.8.7",
        rewriter=RecordingRewriter(),
        max_rewrite_attempts=3,
    )
    assert run.rewrite_attempts_by_label
    assert all(attempts <= 3 for attempts in run.rewrite_attempts_by_label.values())


def test_invalid_observed_verdict_fails_closed(contract_root) -> None:
    manifest = contract_root / "examples" / "eval" / "manifest.json"

    def invalid(claim: dict, events: list[dict]) -> dict:
        return {"status": "verified"}

    with pytest.raises(FakeVerificationImpossible, match="invalid verdict"):
        run_harness(manifest, invalid, split="dev", verifier_version="1.2.3")


def test_verifier_adapter_requires_callable() -> None:
    with pytest.raises(TypeError, match="callable"):
        VerifierAdapter(object())


def _verdict(claim: dict, status: str, codes: list[str] | None = None) -> dict:
    codes = codes or []
    return {
        "schema_version": "1.0.0",
        "verdict_id": f"vd_{int(claim['claim_id'].removeprefix('cl_')) % 9_999_999:07d}",
        "claim_id": claim["claim_id"],
        "match_id": claim["match_id"],
        "attempt": 1,
        "verifier": {
            "version": "3.0.0",
            "stats_engine_version": "0.1.0",
            "judge_deployment": None,
        },
        "status": status,
        "checks": [
            {
                "check": "evidence_resolves",
                "status": "pass" if status == "verified" else "fail",
            }
        ],
        "failure_codes": codes,
        "latency_ms": 1,
    }


class AlwaysRejectVerifier:
    version = "3.0.0"

    def __call__(self, claim: dict, events: list[dict]) -> dict:
        return _verdict(claim, "rejected", ["wrong_value"])


class VerifyRewritesVerifier:
    version = "3.0.0"

    def __call__(self, claim: dict, events: list[dict]) -> dict:
        return _verdict(
            claim,
            "verified" if claim.get("supersedes") else "rejected",
            [] if claim.get("supersedes") else ["wrong_value"],
        )


def test_import_verifier_and_rewriter_by_module_path() -> None:
    from evals.metrics import wilson_interval
    from evals.testing import ExactVerifier

    assert import_verifier("evals.testing.ExactVerifier") is ExactVerifier
    assert import_rewriter("evals.testing.ScriptedRewriter") is ScriptedRewriter
    assert import_verifier("evals.metrics.wilson_interval") is wilson_interval
    with pytest.raises(ModuleNotFoundError):
        import_verifier("evals.not_a_module.Thing")


def test_rewrite_accounting_exhausts_three_attempts(contract_root) -> None:
    manifest = contract_root / "examples" / "eval" / "manifest.json"
    rewriter = ScriptedRewriter()
    run = run_harness(
        manifest,
        AlwaysRejectVerifier(),
        split="test",
        verifier_version="3.0.0",
        rewriter=rewriter,
    )
    assert set(run.rewrite_attempts_by_label) == {"lb_0000007", "lb_0000010"}
    assert all(attempts == 3 for attempts in run.rewrite_attempts_by_label.values())
    overall = run.metrics["overall"]["overall"]
    assert overall.rewrite.denominator == 2
    assert overall.rewrite.numerator == 0
    assert rewriter.calls == 6


def test_rewrite_accounting_stops_on_first_success(contract_root) -> None:
    manifest = contract_root / "examples" / "eval" / "manifest.json"
    rewriter = ScriptedRewriter()
    run = run_harness(
        manifest,
        VerifyRewritesVerifier(),
        split="test",
        verifier_version="3.0.0",
        rewriter=rewriter,
    )
    assert set(run.rewrite_attempts_by_label) == {"lb_0000007", "lb_0000010"}
    assert all(attempts == 1 for attempts in run.rewrite_attempts_by_label.values())
    overall = run.metrics["overall"]["overall"]
    assert overall.rewrite.numerator == overall.rewrite.denominator == 2
    assert rewriter.calls == 2


def test_rewrite_accounting_without_a_rewriter(contract_root) -> None:
    manifest = contract_root / "examples" / "eval" / "manifest.json"
    run = run_harness(
        manifest,
        AlwaysRejectVerifier(),
        split="test",
        verifier_version="3.0.0",
    )
    assert run.rewrite_attempts_by_label == {}
    overall = run.metrics["overall"]["overall"]
    assert overall.rewrite.denominator == 0


def test_verifier_adapter_does_not_retry_real_type_errors() -> None:
    calls: list[list[dict]] = []

    def verifier(claim: dict, events: list[dict]) -> dict:
        calls.append(events)
        raise TypeError("raised inside the verifier")

    adapter = VerifierAdapter(verifier)
    with pytest.raises(TypeError, match="raised inside the verifier"):
        adapter({}, [])
    assert len(calls) == 1


def test_verifier_adapter_supports_keyword_only_events() -> None:
    seen: dict = {}

    def verifier(claim: dict, *, events: list[dict]) -> dict:
        seen["events"] = events
        return {}

    assert VerifierAdapter(verifier)({}, [1, 2]) == {}
    assert seen["events"] == [1, 2]


def test_verifier_adapter_supports_positional_only_events() -> None:
    def verifier(claim: dict, events: list[dict], /) -> dict:
        return {"events": events}

    assert VerifierAdapter(verifier)({}, [1]) == {"events": [1]}


def test_verifier_adapter_supports_var_keywords() -> None:
    def verifier(claim: dict, **kwargs) -> dict:
        return kwargs

    assert VerifierAdapter(verifier)({}, [1]) == {"events": [1]}


def test_verifier_adapter_binds_renamed_positional_parameter_with_var_keywords() -> None:
    def verifier(claim: dict, stream: list[dict], **kwargs) -> dict:
        return {"stream": stream, "kwargs": kwargs}

    assert VerifierAdapter(verifier)({}, [1]) == {"stream": [1], "kwargs": {}}


def test_verifier_adapter_binds_positional_only_events_with_var_keywords() -> None:
    def verifier(claim: dict, events: list[dict], /, **kwargs) -> dict:
        return {"events": events, "kwargs": kwargs}

    assert VerifierAdapter(verifier)({}, [1]) == {"events": [1], "kwargs": {}}
