"""Lane-review checks that pass on the current implementation (coverage evidence).

These tests are independent of the implementer's suite; they pin behaviour the
requirements state but the lane tests do not exercise directly.
"""

from __future__ import annotations

import copy

import pytest
from overlay.compile import FixedClock, compile_overlays
from overlay.config import OverlayConfig
from overlay.models import OverlayCandidate
from overlay.resolver import resolve

STAGES = {"interpret": 1, "explain": 0, "verify": 0, "render": 1}


def _compile(fixture_docs, **overrides):
    kwargs = {
        "events": fixture_docs["events"],
        "claims": fixture_docs["claims"],
        "verdicts": fixture_docs["verdicts"],
        "snapshots": fixture_docs["snapshots"],
        "profiles": fixture_docs["profiles"],
        "clock": FixedClock("2026-10-14T11:00:00.000Z"),
        "stage_timings": dict(STAGES),
    }
    kwargs.update(overrides)
    return compile_overlays(**kwargs)


def test_latest_verdict_decides_eligibility_not_any_verified_verdict(fixture_docs):
    """Fail closed: an older verified verdict must not outvote a newer rejection."""
    verdicts = copy.deepcopy(fixture_docs["verdicts"])
    rejected = copy.deepcopy(next(v for v in verdicts if v["verdict_id"] == "vd_0000002"))
    rejected["claim_id"] = "cl_0000001"
    rejected["verdict_id"] = "vd_0000099"
    rejected["attempt"] = 2
    verdicts.append(rejected)

    result = _compile(fixture_docs, verdicts=verdicts)
    cards = [
        o for o in result.overlays
        if o["kind"] == "stat_card" and "cl_0000001" in o["source"]["claim_ids"]
    ]
    assert cards
    assert all(
        o["disposition"] == "dropped" and o["drop_reason"] == "unverified" for o in cards
    )
    assert result.metrics.unverified_shown == 0


def test_missing_profile_language_rendering_produces_no_lower_third(fixture_docs):
    """Never silently fall back to English when the profile language has no rendering."""
    claims = copy.deepcopy(fixture_docs["claims"])
    for claim in claims:
        claim["renderings"] = [r for r in claim["renderings"] if r["lang"] != "sw"]

    result = _compile(fixture_docs, claims=claims, profiles=[fixture_docs["profiles"][1]])

    assert not [o for o in result.overlays if o["kind"] == "lower_third"]
    assert all(o["lang"] == "sw" for o in result.overlays)


def test_unicode_rendering_is_copied_byte_for_byte(fixture_docs):
    claims = copy.deepcopy(fixture_docs["claims"])
    text = 'Déjà vu: «shut» 20 s baadaye 😀 \u0301 combining accent stays'
    claim = next(c for c in claims if c["claim_id"] == "cl_0000005")
    claim["renderings"][0]["text"] = text

    result = _compile(fixture_docs, claims=claims, profiles=[fixture_docs["profiles"][0]])
    thirds = [
        o for o in result.overlays
        if o["kind"] == "lower_third" and o["source"]["claim_ids"] == ["cl_0000005"]
    ]
    assert thirds
    assert all(o["payload"]["text"] == text for o in thirds)


def test_empty_inputs_fail_loudly(fixture_docs):
    with pytest.raises(ValueError, match="at least one event"):
        _compile(fixture_docs, events=[])
    with pytest.raises(ValueError, match="at least one active profile"):
        _compile(fixture_docs, profiles=[])


def test_overlay_exactly_at_the_wait_limit_is_scheduled_not_stale():
    """`stale` requires a wait *over* the limit (contract: stale needs delay > MAX)."""
    config = OverlayConfig()
    limit = config.queue_limit_for("lower_third")
    candidate = OverlayCandidate(
        overlay_id="ov_0000001",
        kind="lower_third",
        profile_id="prof_test",
        lang="en",
        match_id="match-test",
        trigger_seq=1,
        trigger_time_ms=0,
        start_ms=limit,
        duration_ms=500,
        priority=50,
        source={"claim_ids": []},
        payload={},
        eligible=True,
        tier="narrative",
        stage_timings={},
        sequence=1,
    )

    decisions = resolve([candidate], config)

    assert decisions[0].disposition == "scheduled"
