from __future__ import annotations

import copy

import validate as contracts
from verifier import Verifier
from verifier.causal import pattern_matches, registered_pattern_names
from verifier.rendering import extract_numbers

from receipts_common.store.memory import MemoryStore

from .helpers import SequenceProvider, fixture_llm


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


TEAM_X = {"entity_type": "team", "entity_id": "t_x"}


def test_three_causal_patterns_are_registered():
    assert registered_pattern_names() == (
        "forced_turnover",
        "turnover_to_chance",
        "pass_to_shot",
    )


def test_invented_causal_link_is_explained(events, claims, snapshots, labels):
    label = next(x for x in labels if x["label_id"] == "lb_0000009")
    claim = copy.deepcopy(label["claim"])
    scoped = [copy.deepcopy(claims[0]), copy.deepcopy(claims[2]), claim]
    verifier = Verifier(
        events=events,
        claims=scoped,
        snapshots=snapshots,
        llm=fixture_llm(),
    )

    verdict = verifier.check(claim)

    assert verdict is not None
    assert verdict["status"] == "rejected"
    assert "unsupported_causal" in verdict["failure_codes"]
    assert "registered causal pattern" in verdict["rewrite_hint"]


def test_reversed_causal_order_is_rejected(events, claims, snapshots, labels):
    label = next(x for x in labels if x["label_id"] == "lb_0000010")
    claim = copy.deepcopy(label["claim"])
    scoped = [copy.deepcopy(claims[0]), copy.deepcopy(claims[2]), claim]
    verifier = Verifier(
        events=events,
        claims=scoped,
        snapshots=snapshots,
        llm=fixture_llm(),
    )

    verdict = verifier.check(claim)

    assert verdict is not None
    assert "causal_order_violation" in verdict["failure_codes"]
    assert "cause window ends after the effect window" in verdict["rewrite_hint"]


def test_forced_turnover_pattern_verifies_clean_causal_claim(events, claims, snapshots):
    verifier = Verifier(
        events=events,
        claims=claims,
        snapshots=snapshots,
        llm=fixture_llm(),
    )

    verdict = verifier.check(claims[4])

    assert verdict is not None
    assert verdict["status"] == "verified"
    assert any(
        x["check"] == "causal_plausibility" and x["status"] == "pass" for x in verdict["checks"]
    )


def test_rendering_numeric_prepass_keeps_tolerance_trap(events, claims, snapshots, labels):
    label = next(x for x in labels if x["label_id"] == "lb_0000013")
    claim = copy.deepcopy(label["claim"])
    verifier = Verifier(
        events=events,
        claims=claims + [claim],
        snapshots=snapshots,
        llm=fixture_llm(),
    )

    verdict = verifier.check(claim)

    assert verdict is not None
    assert verdict["status"] == "verified"


def test_contradicting_rendering_number_is_rejected(events, claims, snapshots):
    claim = copy.deepcopy(claims[0])
    claim["claim_id"] = "cl_0000301"
    claim["renderings"] = [
        rendering for rendering in claim["renderings"] if rendering["lang"] == "en"
    ]
    claim["renderings"][0]["text"] = "Northgate's first chance carried 0.13 xG."
    provider = SequenceProvider([])
    verifier = Verifier(
        events=events,
        claims=[claim],
        snapshots=snapshots,
        llm=fixture_llm(provider),
    )

    verdict = verifier.check(claim)

    assert verdict is not None
    assert "rendering_contradicts" in verdict["failure_codes"]
    assert provider.calls == 0


def test_translation_digit_drift_is_rejected_deterministically(events, claims, snapshots, labels):
    label = next(x for x in labels if x["label_id"] == "lb_0000012")
    claim = copy.deepcopy(label["claim"])
    provider = SequenceProvider([])
    verifier = Verifier(
        events=events,
        claims=claims + [claim],
        snapshots=snapshots,
        llm=fixture_llm(provider),
    )

    verdict = verifier.check(claim)

    assert verdict is not None
    assert "translation_drift" in verdict["failure_codes"]
    assert provider.calls == 0


def test_extract_numbers_preserves_shirt_reference_context():
    assert extract_numbers("No. 5 pressed No. 10 after 20 seconds and 0.31 xG") == [
        ("5", True),
        ("10", True),
        ("20", False),
        ("0.31", False),
    ]


def test_forced_turnover_pattern_matches_its_endpoints():
    events = [
        _event("ev_p", 1, "pressure", 1000, team="t_x", player="p_a",
               payload={"forced_turnover": True, "distance_m": 2.0}),
        _event("ev_t", 3, "tackle", 4000, team="t_x", player="p_b",
               payload={"outcome": "won"}),
    ]
    cause = _pattern_claim("cl_c", "pressure", TEAM_X, {"from_ms": 500, "to_ms": 2000}, "ev_p")
    effect = _pattern_claim("cl_e", "tackle", TEAM_X, {"from_ms": 3500, "to_ms": 5000}, "ev_t")

    assert pattern_matches(cause, effect, events) == ("forced_turnover",)


def test_turnover_to_chance_pattern_matches_its_endpoints():
    events = [
        _event("ev_pc", 1, "possession_change", 1000, team="t_x", payload={"cause": "tackle"}),
        _event("ev_sh", 3, "shot", 9000, team="t_x", player="p_a"),
    ]
    cause = _pattern_claim(
        "cl_c", "possession_change", TEAM_X, {"from_ms": 500, "to_ms": 2000}, "ev_pc"
    )
    effect = _pattern_claim("cl_e", "shot", TEAM_X, {"from_ms": 8000, "to_ms": 10000}, "ev_sh")

    assert pattern_matches(cause, effect, events) == ("turnover_to_chance",)


def test_pass_to_shot_pattern_matches_its_endpoints():
    events = [
        _event("ev_pass", 1, "pass", 1000, team="t_x", player="p_a"),
        _event("ev_sh", 3, "shot", 5000, team="t_x", player="p_b",
               payload={"assist_event_id": "ev_pass"}),
    ]
    cause = _pattern_claim("cl_c", "pass", TEAM_X, {"from_ms": 500, "to_ms": 2000}, "ev_pass")
    effect = _pattern_claim("cl_e", "shot", TEAM_X, {"from_ms": 4000, "to_ms": 6000}, "ev_sh")

    assert pattern_matches(cause, effect, events) == ("pass_to_shot",)


def test_patterns_reject_events_outside_their_time_limits():
    events = [
        _event("ev_pass", 1, "pass", 1000, team="t_x", player="p_a"),
        _event("ev_sh", 3, "shot", 20000, team="t_x", player="p_b"),
    ]
    cause = _pattern_claim("cl_c", "pass", TEAM_X, {"from_ms": 500, "to_ms": 2000}, "ev_pass")
    effect = _pattern_claim("cl_e", "shot", TEAM_X, {"from_ms": 19000, "to_ms": 21000}, "ev_sh")

    assert pattern_matches(cause, effect, events) == ()


def test_causal_dependencies_are_verified_before_ordering(events, claims, snapshots, labels):
    label = next(x for x in labels if x["label_id"] == "lb_0000009")
    claim = copy.deepcopy(label["claim"])
    store = MemoryStore()
    verifier = Verifier(
        events=events,
        claims=[copy.deepcopy(claims[0]), copy.deepcopy(claims[2]), claim],
        snapshots=snapshots,
        store=store,
        llm=fixture_llm(),
    )

    verdict = verifier.check(claim)

    assert verdict is not None
    assert "unsupported_causal" in verdict["failure_codes"]
    stored = {item["claim_id"] for item in store.list_documents("verdicts")}
    assert {"cl_0000001", "cl_0000003"} <= stored


def test_causal_depends_on_must_equal_cause_and_effect(events, claims, snapshots):
    claim = copy.deepcopy(claims[3])
    claim["claim_id"] = "cl_0000400"
    claim["depends_on"] = []
    verifier = Verifier(events=events, claims=claims, snapshots=snapshots, llm=fixture_llm())

    verdict = verifier.check(claim)

    assert verdict is not None
    assert "causal_order_violation" in verdict["failure_codes"]


def test_causal_with_a_rejected_dependency_is_rejected(events, claims, snapshots):
    """F9: the cause exists under the cited id but its latest verdict is rejected."""
    cause = copy.deepcopy(claims[1])
    cause["claim_id"] = "cl_0000002"
    cause["assertion"]["subject"] = {"entity_type": "player", "entity_id": "p_206"}
    causal = copy.deepcopy(claims[3])
    causal["claim_id"] = "cl_0000401"
    verifier = Verifier(
        events=events,
        claims=[cause, copy.deepcopy(claims[2]), causal],
        snapshots=snapshots,
        llm=fixture_llm(),
    )
    assert verifier.check(cause)["status"] == "rejected"

    verdict = verifier.check(causal)

    assert verdict is not None
    assert "causal_order_violation" in verdict["failure_codes"]
    assert "verify the cause and effect claims first" in verdict["rewrite_hint"]


def test_nested_causal_claim_gets_a_verdict(events, claims, snapshots):
    """F1: a causal claim may cite another causal claim; no KeyError."""
    nested = copy.deepcopy(claims[3])
    nested["claim_id"] = "cl_0000900"
    nested["assertion"]["cause_claim_id"] = "cl_0000004"
    nested["depends_on"] = ["cl_0000004", "cl_0000003"]
    all_claims = claims + [nested]
    assert contracts.validate_claim(nested) == []
    assert contracts.check_claims(all_claims, events, snapshots) == []

    verdict = Verifier(events=events, claims=all_claims, snapshots=snapshots).check(nested)

    assert verdict is not None
    assert contracts.validate_verdict(verdict) == []


def test_forced_turnover_requires_team_distance_and_five_seconds():
    """F7: design pattern 1 needs the same team, <= 10 m and <= 5 s."""
    pressure = _event(
        "ev_p", 1, "pressure", 1000, team="t_x", player="p_a",
        payload={"forced_turnover": True, "distance_m": 2.0},
    )
    other_team = _event("ev_t", 3, "tackle", 4000, team="t_y", player="p_b",
                        payload={"outcome": "won"})
    far_pressure = _event(
        "ev_p", 1, "pressure", 1000, team="t_x", player="p_a",
        payload={"forced_turnover": True, "distance_m": 50.0},
    )
    same_team = _event("ev_t", 3, "tackle", 4000, team="t_x", player="p_b",
                       payload={"outcome": "won"})
    late_change = _event("ev_pc", 3, "possession_change", 10000, team="t_x",
                         payload={"cause": "tackle"})
    cause = _pattern_claim("cl_c", "pressure", TEAM_X, {"from_ms": 500, "to_ms": 2000}, "ev_p")
    tackle = _pattern_claim("cl_e", "tackle", TEAM_X, {"from_ms": 3500, "to_ms": 5000}, "ev_t")
    change = _pattern_claim(
        "cl_e", "possession_change", TEAM_X, {"from_ms": 9000, "to_ms": 11000}, "ev_pc"
    )

    assert pattern_matches(cause, tackle, [pressure, other_team]) == ()
    assert pattern_matches(cause, tackle, [far_pressure, same_team]) == ()
    assert pattern_matches(cause, change, [pressure, late_change]) == ()
    assert pattern_matches(cause, tackle, [pressure, same_team]) == ("forced_turnover",)


def test_causal_rendering_seconds_inside_a_dependency_window_is_allowed(
    events, claims, snapshots
):
    """F18: a causal claim has no window of its own; its dependencies' windows count."""
    claim = copy.deepcopy(claims[3])
    claim["claim_id"] = "cl_0000950"
    claim["renderings"] = [
        {
            "lang": "en",
            "text": "Aldermoor won it back within 5 seconds.",
            "origin": "authored",
            "human_reviewed": False,
        }
    ]

    verdict = Verifier(events=events, claims=claims, snapshots=snapshots).check(claim)

    assert verdict is not None
    assert verdict["status"] == "verified", verdict["failure_codes"]


def test_seconds_inside_the_claim_window_are_allowed(events, claims, snapshots):
    """F18: an in-window time is not a contradiction just because it is not a bound."""
    claim = copy.deepcopy(claims[0])
    claim["claim_id"] = "cl_0000951"
    claim["renderings"] = claim["renderings"][:1]
    claim["renderings"][0]["text"] += " It came at 10 seconds."

    verdict = Verifier(events=events, claims=[claim], snapshots=snapshots).check(claim)

    assert verdict is not None
    assert "rendering_contradicts" not in verdict["failure_codes"]


def test_possession_spell_ends_at_a_second_change():
    """F9 guard: pass-to-shot only matches inside the spell the pass started."""
    events = [
        _event("ev_p", 1, "pass", 1000, team="t_x", player="p_a"),
        _event("ev_pc", 2, "possession_change", 2000, team="t_y",
               payload={"cause": "interception"}),
        _event("ev_sh", 3, "shot", 5000, team="t_x", player="p_b",
               payload={"assist_event_id": "ev_p"}),
    ]
    cause = _pattern_claim("cl_c", "pass", TEAM_X, {"from_ms": 500, "to_ms": 2000}, "ev_p")
    effect = _pattern_claim("cl_e", "shot", TEAM_X, {"from_ms": 4000, "to_ms": 6000}, "ev_sh")

    assert pattern_matches(cause, effect, events) == ()


def test_causal_dependency_with_a_rejected_verdict_blocks_order(events, claims, snapshots):
    """F9 guard: the cause must hold a latest *verified* verdict, not just any verdict."""
    cause = copy.deepcopy(claims[1])
    cause["claim_id"] = "cl_0000002"
    cause["assertion"]["subject"] = {"entity_type": "player", "entity_id": "p_206"}
    causal = copy.deepcopy(claims[3])
    causal["claim_id"] = "cl_0000403"
    verifier = Verifier(
        events=events,
        claims=[cause, copy.deepcopy(claims[2]), causal],
        snapshots=snapshots,
    )
    assert verifier.check(cause)["status"] == "rejected"

    verdict = verifier.check(causal)

    assert verdict is not None
    assert "causal_order_violation" in verdict["failure_codes"]


def test_causal_with_a_pending_dependency_emits_no_verdict(events, claims, snapshots):
    causal = copy.deepcopy(claims[3])
    causal["claim_id"] = "cl_0000402"
    dependency = copy.deepcopy(claims[1])
    dependency["renderings"][0]["text"] += " It was the best of the half."
    provider = SequenceProvider([TimeoutError("judge unavailable")])
    verifier = Verifier(
        events=events,
        claims=[copy.deepcopy(claims[0]), dependency, copy.deepcopy(claims[2]), causal],
        snapshots=snapshots,
        llm=fixture_llm(provider),
    )

    assert verifier.check(causal) is None
