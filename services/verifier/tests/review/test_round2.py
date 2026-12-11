"""Round-2 lane-review probes (re-review of the fix commit).

Failing test = new finding appended to .agent/REVIEW-lane.md.
"""

from __future__ import annotations

import copy

import validate as contracts
from verifier import Verifier


def test_evidence_without_a_role_gets_a_verdict(events, claims, snapshots):
    """EvidenceRef.role is optional in the claim contract (F17)."""
    claim = copy.deepcopy(claims[1])
    claim["claim_id"] = "cl_0000970"
    claim["evidence"] = [{"kind": "event", "event_id": "ev_0000006"}]
    assert contracts.validate_claim(claim) == []
    assert contracts.check_claims([claim], events, snapshots) == []

    verdict = Verifier(events=events, claims=[claim], snapshots=snapshots).check(claim)

    assert verdict is not None
