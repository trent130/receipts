from __future__ import annotations

import copy

from verifier import Verifier
from verifier.causal import registered_pattern_names
from verifier.rendering import extract_numbers

from .helpers import SequenceProvider, fixture_llm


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
