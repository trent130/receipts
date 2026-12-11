from __future__ import annotations

import copy

import pytest
import validate
from verifier import Verifier
from verifier.checks import attribution_code, numeric_result, satisfies
from verifier.facts import roster_from_events
from verifier.rendering import numeric_failure

from .helpers import fixture_llm


@pytest.mark.parametrize(
    ("label_id", "code"),
    [
        ("lb_0000005", "wrong_value"),
        ("lb_0000006", "wrong_player"),
        ("lb_0000007", "wrong_time_window"),
        ("lb_0000008", "future_leak"),
    ],
)
def test_fixture_deterministic_corruptions_are_rejected(
    label_id, code, events, claims, snapshots, labels
):
    label = next(x for x in labels if x["label_id"] == label_id)
    claim = copy.deepcopy(label["claim"])
    verifier = Verifier(
        events=events,
        claims=claims + [claim],
        snapshots=snapshots,
        llm=fixture_llm(),
    )

    verdict = verifier.check(claim)

    assert verdict is not None
    assert verdict["status"] == "rejected"
    assert code in verdict["failure_codes"]
    assert verdict["rewrite_hint"]


def test_fabricated_event_is_not_found(events, claims, snapshots):
    claim = copy.deepcopy(claims[1])
    claim["claim_id"] = "cl_0000201"
    claim["evidence"][0]["event_id"] = "ev_0000099"
    verifier = Verifier(events=events, claims=[claim], snapshots=snapshots, llm=fixture_llm())

    verdict = verifier.check(claim)

    assert verdict is not None
    assert "evidence_not_found" in verdict["failure_codes"]
    assert any(
        c["check"] == "evidence_resolves" and c["status"] == "fail" for c in verdict["checks"]
    )


def test_metric_comparison_and_trend(events, snapshots):
    comparison = {
        "schema_version": "1.0.0",
        "claim_id": "cl_0000202",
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
                "text": "Northgate had more xG than Aldermoor.",
                "origin": "authored",
                "human_reviewed": False,
            }
        ],
        "salience": 0.5,
    }
    trend = copy.deepcopy(comparison)
    trend["claim_id"] = "cl_0000203"
    trend["assertion"] = {
        "kind": "metric_trend",
        "subject": {"entity_type": "team", "entity_id": "t_ngt"},
        "metric": "xg",
        "baseline_window": {"from_ms": 0, "to_ms": 10000},
        "comparison_window": {"from_ms": 10001, "to_ms": 20500},
        "direction": "increase",
    }
    trend["evidence"] = copy.deepcopy(claims_evidence_for_trend())
    comparison["renderings"][0]["text"] = "Northgate led on xG, 0.31 to 0.0."
    trend["renderings"][0]["text"] = "Northgate's xG went from 0.0 to 0.31."
    wrong = copy.deepcopy(comparison)
    wrong["claim_id"] = "cl_0000205"
    wrong["renderings"][0]["text"] = "Northgate led on xG, 0.31 to 0.9."
    verifier = Verifier(
        events=events,
        claims=[comparison, trend, wrong],
        snapshots=snapshots,
        llm=fixture_llm(),
    )

    assert verifier.check(comparison)["status"] == "verified"
    assert verifier.check(trend)["status"] == "verified"
    wrong_verdict = verifier.check(wrong)
    assert "rendering_contradicts" in wrong_verdict["failure_codes"]
    assert "rendering_adds_detail" not in wrong_verdict["failure_codes"]


@pytest.mark.parametrize(
    ("relation", "left", "right", "margin", "expected"),
    [
        # greater: an inclusive minimum lead, in the claimed direction only
        ("greater", "t_brindlefen", "t_aurelith", 1, True),  # exact margin passes
        ("greater", "t_brindlefen", "t_aurelith", 2, False),  # margin - 1 fails
        ("greater", "t_aurelith", "t_brindlefen", 1, False),  # wrong direction
        # less: the same, mirrored
        ("less", "t_aurelith", "t_brindlefen", 1, True),  # exact margin passes
        ("less", "t_aurelith", "t_brindlefen", 2, False),  # margin - 1 fails
        ("less", "t_brindlefen", "t_aurelith", 1, False),  # wrong direction
        # roughly_equal: symmetric, still an inclusive bound
        ("roughly_equal", "t_brindlefen", "t_aurelith", 1, True),
        ("roughly_equal", "t_brindlefen", "t_aurelith", 0.5, False),
    ],
)
def test_comparison_margin_is_an_inclusive_directional_bound(
    demo_events, relation, left, right, margin, expected
):
    """margin_min is a minimum margin, not an exclusive one (cl_0000005).

    At seq 1217 the demo cut has t_brindlefen 2 - 1 t_aurelith, so a margin of
    1 is exactly met and a margin of 2 cannot be.
    """
    as_of = 1217
    window = {
        "from_ms": 0,
        "to_ms": max(
            event["match_time_ms"] for event in demo_events if event["seq"] <= as_of
        ),
    }
    assertion = {
        "kind": "metric_comparison",
        "metric": "goals",
        "window": window,
        "left": {"entity_type": "team", "entity_id": left},
        "right": {"entity_type": "team", "entity_id": right},
        "relation": relation,
        "margin_min": margin,
    }

    ok, _, detail = numeric_result(demo_events, assertion, as_of)

    assert ok is expected
    if expected:
        assert detail is None
    else:
        assert detail


def test_undefined_metric_is_rejected_with_specific_hint(events):
    claim = {
        "schema_version": "1.0.0",
        "claim_id": "cl_0000204",
        "match_id": "ngt-ald-demo01",
        "as_of_seq": 3,
        "produced_by": {"agent": "analyst", "run_id": "run_test02", "agent_version": "0.1.0"},
        "assertion": {
            "kind": "metric_value",
            "subject": {"entity_type": "team", "entity_id": "t_ngt"},
            "metric": "pass_accuracy_pct",
            "window": {"from_ms": 0, "to_ms": 0},
            "op": "gt",
            "value": 0,
        },
        "evidence": [{"kind": "event", "event_id": "ev_0000003", "role": "primary"}],
        "depends_on": [],
        "renderings": [
            {
                "lang": "en",
                "text": "Northgate completed passes.",
                "origin": "authored",
                "human_reviewed": False,
            }
        ],
        "salience": 0.2,
    }
    verifier = Verifier(events=events, claims=[claim], llm=fixture_llm())

    verdict = verifier.check(claim)

    assert verdict is not None
    assert "wrong_value" in verdict["failure_codes"]
    assert "undefined in this window" in verdict["rewrite_hint"]


def test_attribution_rules_prefer_the_first_matching_rule():
    assert attribution_code([], "pressure", event_type_known=False) == "evidence_irrelevant"
    assert (
        attribution_code([], "pressure", event_type_known=True, wrong_player=True) == "wrong_player"
    )
    assert attribution_code([], "pressure", event_type_known=True, wrong_time=True) == (
        "wrong_time_window"
    )
    assert attribution_code([], "pressure", context_only=True) == "missing_evidence"


def claims_evidence_for_trend():
    return [
        {"kind": "event", "event_id": "ev_0000004", "role": "primary"},
        {"kind": "event", "event_id": "ev_0000015", "role": "primary"},
    ]


def test_invalid_seq_range_is_rejected(events, claims, snapshots):
    claim = copy.deepcopy(claims[1])
    claim["claim_id"] = "cl_0000210"
    claim["evidence"] = [{"kind": "seq_range", "from_seq": 10, "to_seq": 5, "role": "primary"}]
    verifier = Verifier(events=events, claims=[claim], snapshots=snapshots)

    verdict = verifier.check(claim)

    assert verdict is not None
    assert "evidence_not_found" in verdict["failure_codes"]
    assert "seq_range is invalid" in verdict["rewrite_hint"]


def test_snapshot_with_the_wrong_as_of_is_rejected(events, claims, snapshots):
    claim = copy.deepcopy(claims[0])
    claim["claim_id"] = "cl_0000211"
    claim["evidence"] = [
        {"kind": "metric_snapshot", "snapshot_id": "snap_0000001", "as_of_seq": 7,
         "role": "primary"}
    ]
    verifier = Verifier(events=events, claims=[claim], snapshots=snapshots)

    verdict = verifier.check(claim)

    assert verdict is not None
    assert "evidence_not_found" in verdict["failure_codes"]
    assert "wrong as-of" in verdict["rewrite_hint"]


def test_window_ending_after_as_of_is_a_future_leak(events, claims, snapshots):
    claim = copy.deepcopy(claims[1])
    claim["claim_id"] = "cl_0000212"
    claim["assertion"]["window"] = {"from_ms": 4000, "to_ms": 6200}
    verifier = Verifier(events=events, claims=[claim], snapshots=snapshots)

    verdict = verifier.check(claim)

    assert verdict is not None
    assert "future_leak" in verdict["failure_codes"]


def test_metric_evidence_must_involve_the_subject(events, claims, snapshots):
    claim = copy.deepcopy(claims[0])
    claim["claim_id"] = "cl_0000213"
    claim["assertion"]["subject"] = {"entity_type": "team", "entity_id": "t_ald"}
    claim["evidence"] = [{"kind": "event", "event_id": "ev_0000015", "role": "primary"}]
    verifier = Verifier(events=events, claims=[claim], snapshots=snapshots)

    verdict = verifier.check(claim)

    assert verdict is not None
    assert "missing_evidence" in verdict["failure_codes"]
    assert any(
        item["check"] == "evidence_supports_assertion" and item["status"] == "fail"
        for item in verdict["checks"]
    )


def test_metric_snapshot_must_contain_the_metric(events, claims, snapshots):
    claim = copy.deepcopy(claims[0])
    claim["claim_id"] = "cl_0000214"
    claim["assertion"]["metric"] = "passes"
    claim["evidence"] = [
        {"kind": "metric_snapshot", "snapshot_id": "snap_0000001", "as_of_seq": 15,
         "role": "primary"}
    ]
    verifier = Verifier(events=events, claims=[claim], snapshots=snapshots)

    verdict = verifier.check(claim)

    assert verdict is not None
    assert "evidence_irrelevant" in verdict["failure_codes"]


def _cited_event_claim(event: dict, assertion: dict, text: str) -> dict:
    return {
        "schema_version": "1.0.0",
        "claim_id": "cl_0000910",
        "match_id": event["match_id"],
        "as_of_seq": event["seq"],
        "produced_by": {"agent": "analyst", "run_id": "run_c6", "agent_version": "0.1.0"},
        "assertion": assertion,
        "evidence": [{"kind": "event", "event_id": event["event_id"], "role": "primary"}],
        "depends_on": [],
        "renderings": [
            {"lang": "en", "text": text, "origin": "authored", "human_reviewed": False}
        ],
        "salience": 0.7,
    }


def _goal_assertion(shot: dict) -> dict:
    return {
        "kind": "event_occurred",
        "event_type": "shot",
        "subject": {"entity_type": "player", "entity_id": shot["player_id"]},
        "window": {"from_ms": max(0, shot["match_time_ms"] - 1), "to_ms": shot["match_time_ms"]},
        "attributes": {"outcome": shot["payload"]["outcome"]},
    }


def test_shot_xg_rounded_from_the_cited_payload_is_authorised(demo_events):
    """C6: the goal template writes the cited payload's xG at two decimals."""
    shot = next(event for event in demo_events if event["event_id"] == "ev_0000248")
    claim = _cited_event_claim(
        shot,
        _goal_assertion(shot),
        f"A goal; the shot carried {shot['payload']['xg']:.2f} xG.",
    )

    verdict = Verifier(events=demo_events, claims=[claim]).check(claim)

    assert verdict is not None
    assert verdict["status"] == "verified", verdict["failure_codes"]


def test_high_xg_number_from_the_cited_payload_is_authorised(demo_events):
    shot = next(event for event in demo_events if event["event_id"] == "ev_0000931")
    claim = _cited_event_claim(
        shot,
        {
            "kind": "metric_value",
            "subject": {"entity_type": "team", "entity_id": shot["team_id"]},
            "metric": "xg",
            "window": {"from_ms": 0, "to_ms": shot["match_time_ms"]},
            "op": "gte",
            "value": 0.25,
        },
        f"A high-quality chance worth {shot['payload']['xg']:.2f} xG.",
    )

    verdict = Verifier(events=demo_events, claims=[claim]).check(claim)

    assert verdict is not None
    assert verdict["status"] == "verified", verdict["failure_codes"]


def test_invented_number_is_still_rejected(demo_events):
    """C6: payload authorisation does not accept a number nobody cited."""
    shot = next(event for event in demo_events if event["event_id"] == "ev_0000248")
    claim = _cited_event_claim(shot, _goal_assertion(shot), "A goal; the shot carried 0.99 xG.")

    verdict = Verifier(events=demo_events, claims=[claim]).check(claim)

    assert verdict is not None
    assert verdict["status"] == "rejected"
    assert "rendering_adds_detail" in verdict["failure_codes"]


def test_seq_range_payload_does_not_authorise_numbers(demo_events):
    """C6: only explicitly cited events open the gate, not every event in a range."""
    shot = next(event for event in demo_events if event["event_id"] == "ev_0000248")
    claim = _cited_event_claim(
        shot,
        _goal_assertion(shot),
        f"A goal; the shot carried {shot['payload']['xg']:.2f} xG.",
    )
    claim["evidence"] = [
        {"kind": "seq_range", "from_seq": 1, "to_seq": shot["seq"], "role": "primary"}
    ]

    verdict = Verifier(events=demo_events, claims=[claim]).check(claim)

    assert verdict is not None
    assert verdict["status"] == "rejected"
    assert "rendering_adds_detail" in verdict["failure_codes"]


def test_roster_shirt_numbers_are_enforced():
    assertion = {"kind": "metric_value"}

    assert numeric_failure("No. 5 pressed the carrier.", assertion, roster_numbers={"5"}) is None
    assert (
        numeric_failure("No. 99 pressed the carrier.", assertion, roster_numbers={"5"})
        == "rendering_contradicts"
    )


def test_extra_numeral_is_unsupported_detail():
    assertion = {"kind": "metric_value"}

    assert numeric_failure("It was the 7th chance.", assertion) == "rendering_adds_detail"
    assert numeric_failure("It was the 7000th chance.", assertion) == "rendering_contradicts"


def test_evidence_without_a_role_is_context_not_a_crash(events, claims, snapshots):
    """F17: role is optional in the contract; absent is not primary (fail closed)."""
    claim = copy.deepcopy(claims[1])
    claim["claim_id"] = "cl_0000970"
    claim["evidence"] = [{"kind": "event", "event_id": "ev_0000006"}]
    assert validate.validate_claim(claim) == []

    verdict = Verifier(events=events, claims=[claim], snapshots=snapshots).check(claim)

    assert verdict is not None
    assert verdict["status"] == "rejected"
    assert "missing_evidence" in verdict["failure_codes"]


def test_seq_range_without_a_role_does_not_crash(events, claims, snapshots):
    claim = copy.deepcopy(claims[1])
    claim["claim_id"] = "cl_0000971"
    claim["evidence"] = [{"kind": "seq_range", "from_seq": 5, "to_seq": 7}]
    assert validate.validate_claim(claim) == []

    verdict = Verifier(events=events, claims=[claim], snapshots=snapshots).check(claim)

    assert verdict is not None
    assert verdict["status"] == "rejected"


def test_seq_range_evidence_supports_event_occurred(events, claims, snapshots):
    """F3: design 2.3 accepts an event inside a cited seq_range."""
    claim = copy.deepcopy(claims[1])
    claim["claim_id"] = "cl_0000901"
    claim["evidence"] = [{"kind": "seq_range", "from_seq": 5, "to_seq": 7, "role": "primary"}]

    verdict = Verifier(events=events, claims=[claim], snapshots=snapshots).check(claim)

    assert verdict is not None
    assert verdict["status"] == "verified", verdict["failure_codes"]


def test_contradicting_seconds_reference_is_rejected(events, claims, snapshots):
    """F4: '99 seconds' must not be exempt when evidence is at 6.1 s."""
    claim = copy.deepcopy(claims[1])
    claim["claim_id"] = "cl_0000902"
    claim["renderings"][0]["text"] = (
        "Aldermoor's No. 5 pressed Northgate's No. 10 and forced the turnover after 99 seconds."
    )

    verdict = Verifier(events=events, claims=[claim], snapshots=snapshots).check(claim)

    assert verdict is not None
    assert verdict["status"] == "rejected"
    assert "rendering_contradicts" in verdict["failure_codes"]
    assert "99" in verdict["rewrite_hint"]


def test_event_attributes_must_match(events, claims, snapshots):
    """F9 guard: every attributes entry must equal the event payload."""
    claim = copy.deepcopy(claims[1])
    claim["claim_id"] = "cl_0000930"
    claim["assertion"]["attributes"] = {"forced_turnover": False}

    verdict = Verifier(events=events, claims=[claim], snapshots=snapshots).check(claim)

    assert verdict is not None
    assert "wrong_value" in verdict["failure_codes"]


def test_satisfies_strict_boundaries():
    """F9 guard: gt/lt are strict; eq is exact."""
    assert satisfies({"op": "gt", "value": 1.0}, 1.0) is False
    assert satisfies({"op": "lt", "value": 1.0}, 1.0) is False
    assert satisfies({"op": "gte", "value": 1.0}, 1.0) is True
    assert satisfies({"op": "eq", "value": 1.0}, 1.0) is True


def test_roster_extracts_names_and_shirt_numbers(events):
    roster = roster_from_events(events)

    assert "5" in roster.shirt_numbers
    assert "Northgate FC" in roster.names
    assert roster.translation_name_drift("Northgate scored.", "Northgate alifunga.") is None
    assert "Northgate" in roster.translation_name_drift("Northgate scored.", "Timu ilifunga.")
