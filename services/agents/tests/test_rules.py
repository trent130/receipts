"""Fixture-first tests for deterministic rules claims (requirements 1.1, 1.3)."""

from __future__ import annotations

import copy

import validate as contracts
from agents.ids import ClaimIdAllocator
from agents.rules import RulesAnalyst
from agents.verifier import ContractVerifier
from helpers import (
    build_stream,
    load_events,
    load_json,
    period_end,
    player_id,
    possession_change,
    shot,
    team_id,
)


def test_goal_high_xg_and_period_summary_are_valid_fixture_claims():
    events = load_events()
    snapshots = load_json("snapshots.json")
    analyst = RulesAnalyst(ClaimIdAllocator())

    claims = analyst.claims(events, snapshots=snapshots)

    assert {claim["assertion"]["kind"] for claim in claims} >= {
        "event_occurred",
        "metric_comparison",
    }
    assert [claim["claim_id"] for claim in claims] == sorted(claim["claim_id"] for claim in claims)
    assert len({claim["claim_id"] for claim in claims}) == len(claims)
    for claim in claims:
        assert contracts.validate_claim(claim) == []
        assert claim["produced_by"]["agent"] == "analyst"
        assert claim["as_of_seq"] in {15, 16}
    assert contracts.check_claims(claims, events, snapshots) == []


def test_rules_claims_have_reviewed_swahili_and_french_fast_path_templates():
    analyst = RulesAnalyst(ClaimIdAllocator())
    claims = analyst.claims(load_events(), snapshots=load_json("snapshots.json"))

    assert claims
    for claim in claims:
        renderings = {rendering["lang"]: rendering for rendering in claim["renderings"]}
        assert set(renderings) == {"en", "fr", "sw"}
        assert renderings["en"]["origin"] == "authored"
        assert renderings["fr"]["origin"] == "translated"
        assert renderings["sw"]["origin"] == "translated"
        assert renderings["fr"]["human_reviewed"] is True
        assert renderings["sw"]["human_reviewed"] is True
        assert all(1 <= len(rendering["text"]) <= 400 for rendering in renderings.values())


def test_threshold_notice_becomes_a_snapshot_backed_claim():
    events = load_events()
    snapshots = load_json("snapshots.json")
    notices = [
        {
            "type": "threshold",
            "match_id": "ngt-ald-demo01",
            "seq": 10,
            "match_time_ms": 8000,
            "player_id": "p_205",
            "metric": "speed_kmh",
            "snapshot_metric": "top_speed_kmh",
            "threshold": 12.0,
            "observed": 12.4,
            "snapshot_id": "snap_0000002",
        }
    ]

    claims = RulesAnalyst(ClaimIdAllocator()).claims(
        events, snapshots=snapshots, threshold_notices=notices
    )
    threshold = next(claim for claim in claims if claim["assertion"]["kind"] == "metric_value")

    assert threshold["assertion"]["metric"] == "top_speed_kmh"
    assert threshold["assertion"]["value"] == 12.4
    assert threshold["evidence"] == [
        {
            "kind": "metric_snapshot",
            "snapshot_id": "snap_0000002",
            "as_of_seq": 10,
            "role": "primary",
        }
    ]
    assert contracts.validate_claim(threshold) == []
    assert contracts.check_claims([threshold], events, snapshots) == []


def test_rules_analyst_never_uses_future_data_or_invalid_threshold_inputs():
    events = copy.deepcopy(load_events())
    snapshots = load_json("snapshots.json")
    analyst = RulesAnalyst(ClaimIdAllocator())
    bad_notice = {
        "type": "threshold",
        "match_id": events[0]["match_id"],
        "seq": 10,
        "match_time_ms": 8000,
        "player_id": "p_205",
        "metric": "speed_kmh",
        "snapshot_metric": "top_speed_kmh",
        "threshold": 13.0,
        "observed": 12.4,
        "snapshot_id": "snap_0000002",
    }

    claims = analyst.claims(events, snapshots=snapshots, threshold_notices=[bad_notice])

    assert all(claim["as_of_seq"] <= len(events) for claim in claims)
    assert not any(claim["assertion"].get("metric") == "top_speed_kmh" for claim in claims)


def test_high_xg_shot_triggers_a_metric_claim_and_low_xg_does_not():
    home = team_id("home")
    striker = player_id(home)
    high = build_stream([shot(3, team_id=home, player_id=striker, match_time_ms=1000, xg=0.31)])
    low = build_stream([shot(3, team_id=home, player_id=striker, match_time_ms=1000, xg=0.10)])

    high_claims = RulesAnalyst(ClaimIdAllocator()).claims(high)
    low_claims = RulesAnalyst(ClaimIdAllocator()).claims(low)

    assert [c["assertion"]["kind"] for c in high_claims] == ["metric_value"]
    assert high_claims[0]["assertion"]["metric"] == "xg"
    assert high_claims[0]["assertion"]["op"] == "gte"
    assert low_claims == []


def test_lead_change_trigger_fires_only_when_the_leader_changes():
    home, away = team_id("home"), team_id("away")
    home_scorer, away_scorer = player_id(home), player_id(away)
    stream = build_stream(
        [
            shot(
                3, team_id=home, player_id=home_scorer, match_time_ms=1000, outcome="goal", xg=0.4
            ),
            shot(
                4, team_id=away, player_id=away_scorer, match_time_ms=2000, outcome="goal", xg=0.4
            ),
            shot(
                5, team_id=away, player_id=away_scorer, match_time_ms=3000, outcome="goal", xg=0.4
            ),
        ]
    )

    claims = RulesAnalyst(ClaimIdAllocator()).claims(stream)

    goals = [c for c in claims if c["assertion"].get("attributes", {}).get("outcome") == "goal"]
    lead_changes = [c for c in claims if c["assertion"]["kind"] == "metric_comparison"]
    assert len(goals) == 3
    assert len(lead_changes) == 1
    # The leader changed on the third goal (away took a 2-1 lead), not on the first two.
    assert lead_changes[0]["as_of_seq"] == 5
    assert contracts.check_claims(claims, stream) == []


def test_rules_claims_are_deterministic_and_never_call_a_model():
    events = load_events()
    snapshots = load_json("snapshots.json")

    first = RulesAnalyst(ClaimIdAllocator()).claims(events, snapshots=snapshots)
    second = RulesAnalyst(ClaimIdAllocator()).claims(
        copy.deepcopy(events), snapshots=copy.deepcopy(snapshots)
    )

    assert first == second
    source = __import__("inspect").getsource(__import__("agents.rules", fromlist=["x"]))
    assert "receipts_common.llm" not in source
    assert "LLMClient" not in source


def test_period_summary_verifies_when_the_away_team_leads():
    home, away = team_id("home"), team_id("away")
    stream = build_stream(
        [
            possession_change(3, team_id=home, match_time_ms=100),
            shot(4, team_id=away, player_id=player_id(away), match_time_ms=1000, outcome="goal"),
            period_end(5, 2000),
        ]
    )

    claims = RulesAnalyst(ClaimIdAllocator()).claims(stream)
    summary = next(c for c in claims if c["evidence"][0]["kind"] == "seq_range")

    assert summary["assertion"]["left"] == {"entity_type": "team", "entity_id": away}
    assert summary["assertion"]["right"] == {"entity_type": "team", "entity_id": home}
    assert next(
        t["name"] for t in load_events()[0]["payload"]["teams"] if t["team_id"] == away
    ) in summary["renderings"][0]["text"]
    verdict = ContractVerifier(ClaimIdAllocator()).verify(
        summary, attempt=1, events=stream, snapshots=[]
    )
    assert verdict["status"] == "verified", [c for c in verdict["checks"] if c["status"] == "fail"]
