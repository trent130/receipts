"""Fail-closed policy: no verified latest verdict means no display, anywhere."""

from __future__ import annotations

import copy

import pytest

from api.fixtures import latest_verdicts, load_world
from api.views import hud_view, overlay_view, recap_view, state_view


@pytest.fixture
def downgraded_world():
    """A world where cl_0000005's latest verdict is rejected (mutated after load)."""
    world = load_world()
    rejected = copy.deepcopy(world._latest["cl_0000005"])
    rejected["status"] = "rejected"
    rejected["failure_codes"] = ["wrong_value"]
    rejected["checks"][0]["status"] = "fail"
    world._latest = latest_verdicts(
        [v for v in world.verdicts if v["claim_id"] != "cl_0000005"] + [rejected]
    )
    return world


def test_overlay_citing_downgraded_claim_disappears(downgraded_world):
    items = overlay_view(
        downgraded_world, downgraded_world.profiles, "prof_analyst_en", demo_mode=True
    )
    ids = [item["overlay"]["overlay_id"] for item in items]
    assert "ov_0000002" not in ids
    assert ids == ["ov_0000004", "ov_0000005", "ov_0000006"]


def test_hud_never_reports_unverified_shown(downgraded_world):
    hud = hud_view(downgraded_world, downgraded_world.profiles, "prof_analyst_en", demo_mode=True)
    assert hud["counters"]["unverified_shown"] == 0
    assert hud["counters"]["claims_rejected"] == 2


def test_state_drops_downgraded_claim(downgraded_world):
    state = state_view(downgraded_world)
    assert [m["claim_id"] for m in state["key_moments"]] == [
        "cl_0000001",
        "cl_0000002",
        "cl_0000003",
    ]
    assert [m["rank"] for m in state["key_moments"]] == [1, 2, 3]


def test_recap_drops_sections_with_unusable_claims(downgraded_world):
    recap = recap_view(
        downgraded_world, downgraded_world.profiles, "prof_analyst_en", demo_mode=True
    )
    assert [section["heading"] for section in recap["sections"]] == ["numbers"]


def test_claim_without_any_verdict_is_not_verified(world):
    assert not world.is_verified("cl_9999999")
    assert world.latest_verdict("cl_9999999") is None


def test_dropped_overlay_is_never_projected(world):
    items = overlay_view(world, world.profiles, "prof_analyst_en", demo_mode=True)
    assert {item["overlay"]["disposition"] for item in items} <= {"scheduled", "preempted"}
