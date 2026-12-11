"""Lane-review tests for spec 04, referenced by .agent/REVIEW-lane.md.

Each test asserts the behaviour the requirements demand. They are expected to fail on
the reviewed tree until the corresponding finding is fixed; the fixer must not delete,
skip or loosen them without an approved entry in the review file.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents.ids import ClaimIdAllocator
from agents.rules import RulesAnalyst
from agents.verifier import ContractVerifier
from helpers import build_stream, load_events, period_end, player_id, shot, team_id


def _verify(claim: dict, events: list[dict], snapshots: list[dict] | None = None) -> dict:
    return ContractVerifier(ClaimIdAllocator()).verify(
        claim, attempt=1, events=events, snapshots=snapshots or []
    )


def _failing(verdict: dict) -> list[dict]:
    return [check for check in verdict["checks"] if check["status"] == "fail"]


def _goal(seq: int, team: str, match_time_ms: int) -> dict:
    return shot(
        seq,
        team_id=team,
        player_id=player_id(team),
        match_time_ms=match_time_ms,
        outcome="goal",
        xg=0.4,
    )


def test_lead_change_claim_can_reach_a_verified_verdict():
    """A lead-change rules claim must be verifiable: 1.1 claims go through the Verifier."""
    home, away = team_id("home"), team_id("away")
    stream = build_stream(
        [
            _goal(3, home, 1000),
            _goal(4, away, 2000),
            _goal(5, away, 3000),
        ]
    )
    claims = RulesAnalyst(ClaimIdAllocator()).claims(stream)
    # Selector updated after the fix (see .agent/REVIEW-lane.md, F3): the lead-change
    # claim is now a metric_comparison assertion instead of an event_occurred claim
    # carrying an attribute the shot payload can never satisfy. The stream has no
    # period_end, so this is the only comparison claim. The assertion is unchanged.
    lead = next(
        claim for claim in claims if claim["assertion"]["kind"] == "metric_comparison"
    )

    verdict = _verify(lead, stream)

    assert verdict["status"] == "verified", _failing(verdict)


def test_period_summary_is_valid_when_the_away_team_leads():
    """A period summary must state the real relation, whichever side leads (1.1, 6.1)."""
    away = team_id("away")
    break_event = period_end(4, 2000)
    break_event["payload"]["added_time_ms"] = 0
    stream = build_stream([_goal(3, away, 1000), break_event])
    claims = RulesAnalyst(ClaimIdAllocator()).claims(stream)
    summary = next(claim for claim in claims if claim["assertion"]["kind"] == "metric_comparison")

    verdict = _verify(summary, stream)

    assert verdict["status"] == "verified", _failing(verdict)


def test_seq_range_evidence_is_limited_to_the_cited_range():
    """The Verifier must not accept an event outside the cited seq_range as support."""
    events = load_events()
    claim = {
        "schema_version": "1.0.0",
        "claim_id": "cl_0000001",
        "match_id": events[0]["match_id"],
        "as_of_seq": len(events),
        "produced_by": {"agent": "analyst", "run_id": "run_review", "agent_version": "0.1.0"},
        "assertion": {
            "kind": "event_occurred",
            "event_type": "pressure",
            "subject": {"entity_type": "player", "entity_id": "p_205"},
            "window": {"from_ms": 4000, "to_ms": 6100},
            "attributes": {"forced_turnover": True},
        },
        "evidence": [
            {"kind": "seq_range", "from_seq": 7, "to_seq": len(events), "role": "primary"}
        ],
        "depends_on": [],
        "renderings": [
            {
                "lang": "en",
                "text": "A turnover followed sustained pressure.",
                "origin": "authored",
                "human_reviewed": False,
            }
        ],
        "salience": 0.5,
    }

    verdict = _verify(claim, events)

    assert verdict["status"] == "rejected", verdict["checks"]
