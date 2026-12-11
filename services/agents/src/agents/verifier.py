"""Verifier boundary and deterministic fixture stubs."""

from __future__ import annotations

from typing import Protocol

from .ids import ClaimIdAllocator


class Verifier(Protocol):
    def verify(
        self,
        claim: dict,
        *,
        attempt: int,
        events: list[dict],
        snapshots: list[dict],
    ) -> dict: ...


class AlwaysAcceptVerifier:
    """Fixture stub for workflow tests and offline integration before spec 03 lands."""

    def __init__(self, ids: ClaimIdAllocator | None = None) -> None:
        self.ids = ids or ClaimIdAllocator()

    def verify(self, claim, *, attempt, events, snapshots):
        return {
            "schema_version": "1.0.0",
            "verdict_id": self.ids.allocate("verdict", claim["match_id"]),
            "claim_id": claim["claim_id"],
            "match_id": claim["match_id"],
            "attempt": attempt,
            "verifier": {
                "version": "0.1.0",
                "stats_engine_version": "0.1.0",
                "judge_deployment": None,
            },
            "status": "verified",
            "checks": [
                {"check": "evidence_resolves", "status": "pass"},
                {"check": "evidence_within_as_of", "status": "pass"},
            ],
            "failure_codes": [],
            "latency_ms": 0,
        }


class AlwaysRejectVerifier(AlwaysAcceptVerifier):
    """Fault-injection stub that fails closed with a useful rewrite hint."""

    def verify(self, claim, *, attempt, events, snapshots):
        verdict = super().verify(
            claim, attempt=attempt, events=events, snapshots=snapshots
        )
        verdict["status"] = "rejected"
        verdict["checks"] = [
            {
                "check": "rendering_entails_assertion",
                "status": "fail",
                "lang": "en",
            }
        ]
        verdict["failure_codes"] = ["rendering_adds_detail"]
        verdict["rewrite_hint"] = "Remove details not present in the assertion."
        return verdict


class CallableVerifier:
    """Adapter for a function that accepts a claim and returns a verdict draft."""

    def __init__(self, function, *, ids: ClaimIdAllocator | None = None) -> None:
        self.function = function
        self.ids = ids or ClaimIdAllocator()

    def verify(self, claim, *, attempt, events, snapshots):
        verdict = self.function(claim, attempt=attempt, events=events, snapshots=snapshots)
        verdict.setdefault("schema_version", "1.0.0")
        verdict.setdefault("verdict_id", self.ids.allocate("verdict", claim["match_id"]))
        verdict.setdefault("claim_id", claim["claim_id"])
        verdict.setdefault("match_id", claim["match_id"])
        verdict.setdefault("attempt", attempt)
        verdict.setdefault(
            "verifier",
            {
                "version": "0.1.0",
                "stats_engine_version": "0.1.0",
                "judge_deployment": None,
            },
        )
        verdict.setdefault("latency_ms", 0)
        return verdict
