from __future__ import annotations

from overlay.config import OverlayConfig
from overlay.models import OverlayCandidate
from overlay.resolver import resolve


def candidate(
    overlay_id: str,
    *,
    trigger_seq: int,
    start_ms: int,
    priority: int,
    kind: str = "lower_third",
    eligible: bool = True,
    trigger_time_ms: int | None = None,
) -> OverlayCandidate:
    return OverlayCandidate(
        overlay_id=overlay_id,
        kind=kind,
        profile_id="prof_test",
        lang="en",
        match_id="match-test",
        trigger_seq=trigger_seq,
        trigger_time_ms=start_ms if trigger_time_ms is None else trigger_time_ms,
        start_ms=start_ms,
        duration_ms=5000,
        priority=priority,
        source={"claim_ids": []},
        payload={},
        eligible=eligible,
        tier="fast",
        stage_timings={"interpret": 0, "explain": 0, "verify": 0, "render": 0},
        sequence=trigger_seq,
    )


def dispositions(decisions):
    return {item.candidate.overlay_id: item.disposition for item in decisions}


def test_stale_candidate_is_dropped_before_collision():
    config = OverlayConfig(
        queue_limits_ms={
            "lower_third": 100,
            "stat_card": 100,
            "momentum_bar": 100,
            "player_tag": 100,
        }
    )
    decisions = resolve(
        [
            # Started 1000 ms of match time after its trigger: over the 100 ms limit.
            candidate(
                "ov_0000001", trigger_seq=1, start_ms=1000, priority=50, trigger_time_ms=0
            ),
            candidate("ov_0000002", trigger_seq=2, start_ms=5000, priority=90),
        ],
        config,
    )
    assert dispositions(decisions)["ov_0000001"] == "dropped"
    assert decisions[0].drop_reason == "stale"
    assert dispositions(decisions)["ov_0000002"] == "scheduled"


def test_candidate_exactly_at_the_wait_limit_is_not_stale():
    config = OverlayConfig()
    limit = config.queue_limit_for("lower_third")
    decisions = resolve(
        [
            candidate(
                "ov_0000001",
                trigger_seq=1,
                start_ms=limit,
                priority=50,
                trigger_time_ms=0,
            )
        ],
        config,
    )

    assert decisions[0].disposition == "scheduled"


def test_newer_equal_priority_candidate_preempts_started_occupant():
    decisions = resolve(
        [
            candidate("ov_0000001", trigger_seq=1, start_ms=1000, priority=70),
            candidate("ov_0000002", trigger_seq=2, start_ms=3000, priority=70),
        ],
        OverlayConfig(),
    )
    assert dispositions(decisions) == {
        "ov_0000001": "preempted",
        "ov_0000002": "scheduled",
    }
    assert decisions[0].displaced_by == "ov_0000002"


def test_candidate_with_same_start_cannot_preempt_and_lower_priority_drops():
    decisions = resolve(
        [
            candidate("ov_0000001", trigger_seq=1, start_ms=1000, priority=80),
            candidate("ov_0000002", trigger_seq=2, start_ms=1000, priority=70),
        ],
        OverlayConfig(),
    )
    assert dispositions(decisions)["ov_0000002"] == "dropped"
    assert decisions[1].drop_reason == "collision"


def test_ineligible_candidate_drops_unverified_even_when_stale():
    decisions = resolve(
        [
            candidate(
                "ov_0000001",
                trigger_seq=1,
                start_ms=1000,
                priority=100,
                eligible=False,
            )
        ],
        OverlayConfig(
            queue_limits_ms={"lower_third": 1, "stat_card": 1, "momentum_bar": 1, "player_tag": 1}
        ),
    )
    assert decisions[0].disposition == "dropped"
    assert decisions[0].drop_reason == "unverified"


def test_resolver_uses_newest_low_priority_occupant_as_deterministic_tiebreak():
    decisions = resolve(
        [
            candidate("ov_0000001", trigger_seq=1, start_ms=1000, priority=50),
            candidate("ov_0000002", trigger_seq=2, start_ms=2000, priority=50),
            candidate("ov_0000003", trigger_seq=3, start_ms=2500, priority=50),
        ],
        OverlayConfig(),
    )
    assert decisions[1].disposition == "preempted"
    assert decisions[1].displaced_by == "ov_0000003"
    assert decisions[0].disposition == "preempted"
    assert decisions[0].displaced_by == "ov_0000002"


def test_player_tag_capacity_allows_three_and_displaces_lowest():
    candidates = [
        candidate(
            f"ov_000000{i}", trigger_seq=i, start_ms=i * 1000, priority=10 + i, kind="player_tag"
        )
        for i in range(1, 5)
    ]
    decisions = resolve(candidates, OverlayConfig())
    assert decisions[0].disposition == "preempted"
    assert decisions[0].displaced_by == "ov_0000004"
    assert all(item.disposition == "scheduled" for item in decisions[1:])
