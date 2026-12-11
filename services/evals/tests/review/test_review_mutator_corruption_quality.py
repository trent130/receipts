"""Independent lane-review tests: the corruption an operator emits must be the one it labels.

Each failing test is the evidence for a finding in ``.agent/REVIEW-lane.md``. They
are not edited or removed without an approved entry in that file.
"""

from __future__ import annotations

import copy
import random

import pytest
from evals.mutator.context import EvalContext
from evals.mutator.operators import Skip, apply_operator


def _payload(claim: dict) -> dict:
    """The claim's meaning; ids and authorship are mutation bookkeeping, not a change."""
    value = copy.deepcopy(claim)
    for key in ("claim_id", "produced_by", "supersedes"):
        value.pop(key, None)
    return value


def _window(assertion: dict) -> dict | None:
    if assertion["kind"] == "metric_trend":
        return assertion["comparison_window"]
    return assertion.get("window")


def _english_claim(claim: dict, text: str) -> dict:
    changed = copy.deepcopy(claim)
    rendering = next(item for item in changed["renderings"] if item["lang"] == "en")
    rendering["text"] = text
    return changed


def _tiny_window_claim(claim: dict) -> dict:
    changed = copy.deepcopy(claim)
    changed["assertion"]["window"] = {"from_ms": 0, "to_ms": 1}
    changed["evidence"] = [{"kind": "event", "event_id": "ev_0000001", "role": "primary"}]
    return changed


@pytest.mark.parametrize(
    ("operator", "make_claim", "base_index"),
    [
        # A 400-character rendering is schema-valid (maxLength 400); appending the
        # superlative and truncating back to 400 leaves the rendering unchanged.
        ("embellish_rendering", lambda claim: _english_claim(claim, "x" * 400), 1),
        # A 1 ms window at 0: the fallback branch keeps from/to unchanged.
        ("shift_window", _tiny_window_claim, 0),
    ],
)
def test_operator_changes_the_claim_or_skips(
    operator: str,
    make_claim,
    base_index: int,
    fixture_stream: list[dict],
    fixture_claims: list[dict],
) -> None:
    """Req 1.3: never emit a no-op. ``_derive`` always changes claim_id/produced_by,
    so the global ``changed == claim`` guard cannot see a semantic no-op."""
    claim = make_claim(fixture_claims[base_index])
    result = apply_operator(
        operator, claim, EvalContext(fixture_stream, siblings=fixture_claims), random.Random(1)
    )
    if isinstance(result, Skip):
        return
    changed, _detail = result
    assert _payload(changed) != _payload(claim), f"{operator} emitted a semantic no-op"


def test_redirect_evidence_stays_within_as_of(
    fixture_stream: list[dict], fixture_claims: list[dict]
) -> None:
    """Req 2.2: redirect_evidence should make the evidence irrelevant, not leak the future."""
    context = EvalContext(fixture_stream, siblings=fixture_claims)
    by_id = {event["event_id"]: event for event in fixture_stream}
    mutations = 0
    for claim in fixture_claims:
        for seed in range(40):
            result = apply_operator(
                "redirect_evidence", copy.deepcopy(claim), context, random.Random(seed)
            )
            if isinstance(result, Skip):
                continue
            mutations += 1
            changed, _detail = result
            for ref in changed["evidence"]:
                if ref["kind"] == "event":
                    assert by_id[ref["event_id"]]["seq"] <= changed["as_of_seq"], (
                        f"redirected to {ref['event_id']} after as_of_seq {changed['as_of_seq']}"
                    )
    assert mutations


def test_redirect_evidence_replaces_the_primary_reference(
    fixture_stream: list[dict], fixture_claims: list[dict]
) -> None:
    """The operator is defined on the primary ref; evidence order is not constrained."""
    claim = copy.deepcopy(fixture_claims[1])
    primary = next(item for item in claim["evidence"] if item.get("role") == "primary")
    claim["evidence"] = [{"kind": "event", "event_id": "ev_0000004", "role": "context"}, primary]
    result = apply_operator(
        "redirect_evidence",
        claim,
        EvalContext(fixture_stream, siblings=fixture_claims),
        random.Random(1),
    )
    assert not isinstance(result, Skip)
    changed, _detail = result
    assert all(item["event_id"] != primary["event_id"] for item in changed["evidence"]), (
        "the primary reference is still cited; a context ref was redirected instead"
    )


def test_invent_causal_link_keeps_cause_before_effect(
    fixture_stream: list[dict], fixture_claims: list[dict]
) -> None:
    """Design: invent a link between two true claims *in the right order*."""
    early = copy.deepcopy(fixture_claims[0])
    early["claim_id"] = "cl_0000901"
    early["assertion"]["window"] = {"from_ms": 0, "to_ms": 1000}
    late = copy.deepcopy(fixture_claims[0])
    late["claim_id"] = "cl_0000902"
    late["assertion"]["window"] = {"from_ms": 5000, "to_ms": 9000}
    pool = [early, late]
    result = apply_operator(
        "invent_causal_link",
        copy.deepcopy(fixture_claims[0]),
        EvalContext(fixture_stream, siblings=pool),
        random.Random(0),
    )
    assert not isinstance(result, Skip)
    changed, _detail = result
    by_id = {item["claim_id"]: item for item in pool}
    cause = _window(by_id[changed["assertion"]["cause_claim_id"]]["assertion"])
    effect = _window(by_id[changed["assertion"]["effect_claim_id"]]["assertion"])
    assert cause["to_ms"] <= effect["to_ms"], "invented link puts the cause after the effect"


def test_shift_window_stays_within_the_as_of_event(
    fixture_stream: list[dict], fixture_claims: list[dict]
) -> None:
    """A window that ends after the as-of event is a different failure than a wrong window."""
    context = EvalContext(fixture_stream, siblings=fixture_claims)
    mutations = 0
    for claim in fixture_claims:
        as_of_time = fixture_stream[claim["as_of_seq"] - 1]["match_time_ms"]
        for seed in range(20):
            result = apply_operator(
                "shift_window", copy.deepcopy(claim), context, random.Random(seed)
            )
            if isinstance(result, Skip):
                continue
            mutations += 1
            changed, _detail = result
            window = changed["assertion"].get("window")
            if window:
                assert window["to_ms"] <= as_of_time, (
                    f"window ends at {window['to_ms']} ms after the as-of event at {as_of_time} ms"
                )
    assert mutations
