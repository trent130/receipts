"""Lane-review probes for spec 03 (verifier).

Each failing test is evidence for a finding in .agent/REVIEW-lane.md. Guard
tests pass on this commit but fail if the protected rule is removed.
"""

from __future__ import annotations

import copy

import validate as contracts
from verifier import Verifier
from verifier.causal import pattern_matches
from verifier.checks import satisfies

TEAM_X = {"entity_type": "team", "entity_id": "t_x"}
TEAM_Y = {"entity_type": "team", "entity_id": "t_y"}


def _event(event_id, seq, type_, time, *, team=None, player=None, payload=None):
    return {
        "event_id": event_id,
        "seq": seq,
        "type": type_,
        "match_time_ms": time,
        "team_id": team,
        "player_id": player,
        "payload": payload or {},
    }


def _pattern_claim(claim_id, event_type, subject, window, event_id):
    return {
        "claim_id": claim_id,
        "assertion": {
            "kind": "event_occurred",
            "event_type": event_type,
            "subject": subject,
            "window": window,
        },
        "evidence": [{"kind": "event", "event_id": event_id, "role": "primary"}],
    }


# --- F1: a causal claim whose cause is itself causal crashes (1.1, 2.5) -------


def test_nested_causal_claim_gets_a_verdict(events, claims, snapshots):
    """A claim may cite any two claim ids; a causal-of-causal must not crash."""
    nested = copy.deepcopy(claims[3])
    nested["claim_id"] = "cl_0000900"
    nested["assertion"]["cause_claim_id"] = "cl_0000004"
    nested["depends_on"] = ["cl_0000004", "cl_0000003"]
    all_claims = claims + [nested]
    assert contracts.validate_claim(nested) == []
    assert contracts.check_claims(all_claims, events, snapshots) == []

    verdict = Verifier(events=events, claims=all_claims, snapshots=snapshots).check(nested)

    assert verdict is not None


# --- F2: a claim with the maximum renderings cannot be verified (1.1, 1.2) ----


def test_claim_with_twelve_renderings_gets_a_valid_verdict(events, claims, snapshots):
    """The claim contract allows 12 renderings; the verdict contract caps checks at 16."""
    claim = copy.deepcopy(claims[1])
    claim["claim_id"] = "cl_0000910"
    base = claim["renderings"][0]
    claim["renderings"] = [base] + [
        {"lang": lang, "text": base["text"], "origin": "translated", "human_reviewed": False}
        for lang in ["sw", "fr", "de", "es", "it", "pt", "nl", "ja", "ko", "zh", "ar"]
    ]
    assert contracts.validate_claim(claim) == []

    verdict = Verifier(events=events, claims=[claim], snapshots=snapshots).check(claim)

    assert verdict is not None
    assert contracts.validate_verdict(verdict) == []


# --- F3: seq_range evidence is ignored by evidence_supports_assertion (2.3) ---


def test_seq_range_evidence_supports_event_occurred(events, claims, snapshots):
    """Design 2.3: a cited event inside a seq_range supports the assertion."""
    claim = copy.deepcopy(claims[1])
    claim["claim_id"] = "cl_0000901"
    claim["evidence"] = [{"kind": "seq_range", "from_seq": 5, "to_seq": 7, "role": "primary"}]
    assert contracts.validate_claim(claim) == []

    verdict = Verifier(events=events, claims=[claim], snapshots=snapshots).check(claim)

    assert verdict is not None
    assert verdict["status"] == "verified", verdict["failure_codes"]


# --- F4: a contradicting time reference in seconds is always exempt (2.7) ----


def test_contradicting_time_reference_is_rejected(events, claims, snapshots):
    claim = copy.deepcopy(claims[1])
    claim["claim_id"] = "cl_0000902"
    claim["renderings"][0]["text"] = (
        "Aldermoor's No. 5 pressed Northgate's No. 10 and forced the turnover after 99 seconds."
    )

    verdict = Verifier(events=events, claims=[claim], snapshots=snapshots).check(claim)

    assert verdict is not None
    assert verdict["status"] == "rejected", "a 99 s reference contradicts evidence at 6.1 s"


# --- F5: a faithful French translation using a decimal comma is rejected (5.1) -


def test_french_decimal_comma_is_not_translation_drift(events, claims, snapshots):
    claim = copy.deepcopy(claims[0])
    claim["claim_id"] = "cl_0000903"
    claim["renderings"].append(
        {
            "lang": "fr",
            "text": "La première occasion de Northgate, à la 20e seconde, valait 0,31 xG.",
            "origin": "translated",
            "human_reviewed": False,
        }
    )

    verdict = Verifier(events=events, claims=[claim], snapshots=snapshots).check(claim)

    assert verdict is not None
    assert "translation_drift" not in verdict["failure_codes"], (
        "0,31 is the French spelling of 0.31, not a changed number"
    )


# --- F6: comparison/trend renderings cannot state their recomputed values (2.7) ---


def test_comparison_rendering_with_recomputed_values_is_not_extra_detail(
    events, claims, snapshots
):
    comparison = {
        "schema_version": "1.0.0",
        "claim_id": "cl_0000920",
        "match_id": "ngt-ald-demo01",
        "as_of_seq": 15,
        "produced_by": {"agent": "analyst", "run_id": "run_test01", "agent_version": "0.1.0"},
        "assertion": {
            "kind": "metric_comparison",
            "metric": "xg",
            "window": {"from_ms": 0, "to_ms": 20500},
            "left": {"entity_type": "team", "entity_id": "t_ngt"},
            "right": {"entity_type": "team", "entity_id": "t_ald"},
            "relation": "greater",
        },
        "evidence": [
            {
                "kind": "metric_snapshot",
                "snapshot_id": "snap_0000001",
                "as_of_seq": 15,
                "role": "primary",
            }
        ],
        "depends_on": [],
        "renderings": [
            {
                "lang": "en",
                "text": "Northgate led on xG, 0.31 to 0.0.",
                "origin": "authored",
                "human_reviewed": False,
            }
        ],
        "salience": 0.5,
    }
    assert contracts.validate_claim(comparison) == []

    verdict = Verifier(events=events, claims=[comparison], snapshots=snapshots).check(comparison)

    assert verdict is not None
    assert verdict["status"] == "verified", verdict["failure_codes"]


def test_trend_rendering_with_recomputed_values_is_not_extra_detail(
    events, claims, snapshots
):
    trend = {
        "schema_version": "1.0.0",
        "claim_id": "cl_0000921",
        "match_id": "ngt-ald-demo01",
        "as_of_seq": 15,
        "produced_by": {"agent": "analyst", "run_id": "run_test01", "agent_version": "0.1.0"},
        "assertion": {
            "kind": "metric_trend",
            "subject": {"entity_type": "team", "entity_id": "t_ngt"},
            "metric": "xg",
            "baseline_window": {"from_ms": 0, "to_ms": 10000},
            "comparison_window": {"from_ms": 10001, "to_ms": 20500},
            "direction": "increase",
        },
        "evidence": [
            {"kind": "event", "event_id": "ev_0000004", "role": "primary"},
            {"kind": "event", "event_id": "ev_0000015", "role": "primary"},
        ],
        "depends_on": [],
        "renderings": [
            {
                "lang": "en",
                "text": "Northgate's xG went from 0.0 to 0.31.",
                "origin": "authored",
                "human_reviewed": False,
            }
        ],
        "salience": 0.4,
    }
    assert contracts.validate_claim(trend) == []

    verdict = Verifier(events=events, claims=[trend], snapshots=snapshots).check(trend)

    assert verdict is not None
    assert verdict["status"] == "verified", verdict["failure_codes"]


# --- F7: forced_turnover ignores team, distance and the 5 s limit (2.6) -------


def test_forced_turnover_requires_the_same_pressing_team():
    """Design pattern 1: the follow-up is by the same pressing team."""
    events = [
        _event(
            "ev_p", 1, "pressure", 1000, team="t_x", player="p_a",
            payload={"forced_turnover": True, "distance_m": 2.0},
        ),
        _event("ev_t", 3, "tackle", 4000, team="t_y", player="p_b", payload={"outcome": "won"}),
    ]
    cause = _pattern_claim("cl_c", "pressure", TEAM_X, {"from_ms": 500, "to_ms": 2000}, "ev_p")
    effect = _pattern_claim("cl_e", "tackle", TEAM_Y, {"from_ms": 3500, "to_ms": 5000}, "ev_t")

    assert pattern_matches(cause, effect, events) == ()


def test_forced_turnover_respects_the_ten_metre_limit():
    """Design pattern 1: the follow-up happens within 10 m."""
    events = [
        _event(
            "ev_p", 1, "pressure", 1000, team="t_x", player="p_a",
            payload={"forced_turnover": True, "distance_m": 50.0},
        ),
        _event("ev_t", 3, "tackle", 4000, team="t_x", player="p_b", payload={"outcome": "won"}),
    ]
    cause = _pattern_claim("cl_c", "pressure", TEAM_X, {"from_ms": 500, "to_ms": 2000}, "ev_p")
    effect = _pattern_claim("cl_e", "tackle", TEAM_X, {"from_ms": 3500, "to_ms": 5000}, "ev_t")

    assert pattern_matches(cause, effect, events) == ()


def test_forced_turnover_follow_up_is_within_five_seconds():
    """Design pattern 1: the follow-up happens within 5 s."""
    events = [
        _event(
            "ev_p", 1, "pressure", 1000, team="t_x", player="p_a",
            payload={"forced_turnover": True},
        ),
        _event(
            "ev_pc", 3, "possession_change", 10000, team="t_x", payload={"cause": "tackle"}
        ),
    ]
    cause = _pattern_claim("cl_c", "pressure", TEAM_X, {"from_ms": 500, "to_ms": 2000}, "ev_p")
    effect = _pattern_claim(
        "cl_e", "possession_change", TEAM_X, {"from_ms": 9000, "to_ms": 11000}, "ev_pc"
    )

    assert pattern_matches(cause, effect, events) == ()


# --- Guards: rules that the current suite does not protect -------------------


def test_guard_causal_dependency_with_a_rejected_verdict_blocks_order(
    events, claims, snapshots
):
    """2.5: the cause must hold a latest *verified* verdict, not just any verdict."""
    cause = copy.deepcopy(claims[1])
    cause["claim_id"] = "cl_0000002"
    cause["assertion"]["subject"] = {"entity_type": "player", "entity_id": "p_206"}
    effect = copy.deepcopy(claims[2])
    causal = copy.deepcopy(claims[3])
    causal["claim_id"] = "cl_0000403"
    verifier = Verifier(
        events=events,
        claims=[cause, effect, causal],
        snapshots=snapshots,
    )
    assert verifier.check(cause)["status"] == "rejected"

    verdict = verifier.check(causal)

    assert verdict is not None
    assert "causal_order_violation" in verdict["failure_codes"]


def test_guard_event_occurred_attributes_must_match(events, claims, snapshots):
    """2.3: the event payload must equal every entry in attributes."""
    claim = copy.deepcopy(claims[1])
    claim["claim_id"] = "cl_0000930"
    claim["assertion"]["attributes"] = {"forced_turnover": False}

    verdict = Verifier(events=events, claims=[claim], snapshots=snapshots).check(claim)

    assert verdict is not None
    assert "wrong_value" in verdict["failure_codes"]


def test_guard_possession_spell_ends_at_a_second_change():
    """2.6: a pattern only matches inside the possession spell it started."""
    events = [
        _event("ev_p", 1, "pass", 1000, team="t_x", player="p_a"),
        _event(
            "ev_pc", 2, "possession_change", 2000, team="t_y",
            payload={"cause": "interception"},
        ),
        _event(
            "ev_sh", 3, "shot", 5000, team="t_x", player="p_b",
            payload={"assist_event_id": "ev_p"},
        ),
    ]
    cause = _pattern_claim("cl_c", "pass", TEAM_X, {"from_ms": 500, "to_ms": 2000}, "ev_p")
    effect = _pattern_claim("cl_e", "shot", TEAM_X, {"from_ms": 4000, "to_ms": 6000}, "ev_sh")

    assert pattern_matches(cause, effect, events) == ()


def test_guard_gt_is_strict():
    """2.4: a strict comparison must fail on equality."""
    assert satisfies({"op": "gt", "value": 1.0}, 1.0) is False
    assert satisfies({"op": "lt", "value": 1.0}, 1.0) is False
    assert satisfies({"op": "eq", "value": 1.0}, 1.0) is True
