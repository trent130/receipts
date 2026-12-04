from __future__ import annotations

import copy
from dataclasses import dataclass

import pytest
from evals.harness import (
    FakeVerificationImpossible,
    VerifierAdapter,
    VersionRequired,
    run_harness,
)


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
            "verdict_id": f"vd_{abs(hash(claim['claim_id'])) % 9_999_999 + 1:07d}",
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


def test_test_split_requires_versions(contract_root) -> None:
    manifest = contract_root / "examples" / "eval" / "manifest.json"
    with pytest.raises(VersionRequired, match="set_version"):
        run_harness(
            manifest,
            ScriptedVerifier(),
            split="test",
            verifier_version="9.8.7",
            require_set_version=False,
        )
    with pytest.raises(VersionRequired, match="verifier version"):
        run_harness(manifest, ScriptedVerifier(), split="test", verifier_version=None)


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
