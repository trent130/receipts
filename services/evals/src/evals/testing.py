"""Deterministic fake Verifier used by acceptance and report smoke tests."""

from __future__ import annotations

import copy


class ExactVerifier:
    def __init__(self, version: str = "0.1.0") -> None:
        self.version = version

    def __call__(self, claim: dict, events: list[dict]) -> dict:
        return {
            "schema_version": "1.0.0",
            "verdict_id": _verdict_id(claim["claim_id"]),
            "claim_id": claim["claim_id"],
            "match_id": claim["match_id"],
            "attempt": 1,
            "verifier": {
                "version": self.version,
                "stats_engine_version": "0.1.0",
                "judge_deployment": None,
            },
            "status": "verified",
            "checks": [{"check": "evidence_resolves", "status": "pass"}],
            "failure_codes": [],
            "latency_ms": 1,
        }


class ScriptedRewriter:
    """Deterministic stand-in for the Narrator, used to test rewrite accounting."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, claim: dict) -> dict:
        self.calls += 1
        rewritten = copy.deepcopy(claim)
        rewritten["claim_id"] = (
            f"cl_{int(claim['claim_id'].removeprefix('cl_')) + 700_000 + self.calls:07d}"
        )
        rewritten["supersedes"] = claim["claim_id"]
        return rewritten


def _verdict_id(claim_id: str) -> str:
    return f"vd_{int(claim_id.removeprefix('cl_')):07d}"
