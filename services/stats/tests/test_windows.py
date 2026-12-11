"""Window handling for snapshots and recompute (requirements 1.2, 4.1).

The fixture-based tests mostly use the whole as-of prefix. These pin the bounds the
engine must honour: a strict sub-window, the inclusive as-of edge and the contract's
maximum match time.
"""

from __future__ import annotations

import copy

import pytest
import stats_ref
import validate as contracts
from stats.service import StatsRequestError, StatsService
from support import MATCH_ID, team

TEAM = team("t_ngt")


def _service(events):
    return StatsService(events)


def test_snapshot_uses_the_requested_sub_window(fixture_events):
    window = {"from_ms": 8000, "to_ms": 20500}
    doc = _service(fixture_events).snapshot(
        MATCH_ID, 15, window, [{"subject": TEAM, "metrics": ["passes", "possession_pct"]}]
    )
    assert doc["window"] == window
    assert contracts.validate_snapshot(doc) == []
    assert contracts.check_snapshots([doc], fixture_events) == []

    ctx = stats_ref.StatsContext(fixture_events, 15)
    whole = {"from_ms": 0, "to_ms": 20500}
    for metric, value in doc["entities"][0]["metrics"].items():
        assert value == ctx.metric(TEAM, metric, window)
        assert value != ctx.metric(TEAM, metric, whole)


def test_recompute_uses_the_requested_sub_window(fixture_events):
    service = _service(fixture_events)
    window = {"from_ms": 8000, "to_ms": 20500}
    result = service.recompute(TEAM, "passes", window, 15)
    assert result["value"] == 1.0
    assert service.recompute(TEAM, "passes", {"from_ms": 0, "to_ms": 20500}, 15)["value"] == 3.0


def test_window_may_end_before_the_as_of_event(fixture_events):
    # as_of is the final period_end (2,820,000 ms), but the window stops at the goal.
    window = {"from_ms": 0, "to_ms": 20500}
    whole = {"from_ms": 0, "to_ms": 2_820_000}
    service = _service(fixture_events)
    doc = service.snapshot(
        MATCH_ID, 16, window, [{"subject": TEAM, "metrics": ["possession_pct"]}]
    )
    assert doc["window"] == window
    assert contracts.validate_snapshot(doc) == []
    assert contracts.check_snapshots([doc], fixture_events) == []
    ctx = stats_ref.StatsContext(fixture_events, 16)
    value = doc["entities"][0]["metrics"]["possession_pct"]
    assert value == ctx.metric(TEAM, "possession_pct", window)
    assert value != ctx.metric(TEAM, "possession_pct", whole)
    assert service.recompute(TEAM, "possession_pct", window, 16)["value"] == value
    assert service.recompute(TEAM, "possession_pct", whole, 16)["value"] != value


def test_from_ms_is_inclusive_and_pinned_to_the_request(fixture_events):
    service = _service(fixture_events)
    # The away pass at 12000 is inside [12000, 20500] and outside [12001, 20500].
    away = team("t_ald")
    inside = service.recompute(away, "passes", {"from_ms": 12000, "to_ms": 20500}, 15)
    outside = service.recompute(away, "passes", {"from_ms": 12001, "to_ms": 20500}, 15)
    assert inside["value"] == 1.0
    assert outside["value"] == 0.0


@pytest.mark.parametrize("as_of_seq", [4, 9, 15, 16])
def test_one_millisecond_after_the_as_of_event_is_rejected(fixture_events, as_of_seq):
    as_of_time = fixture_events[as_of_seq - 1]["match_time_ms"]
    window = {"from_ms": 0, "to_ms": as_of_time + 1}
    service = _service(fixture_events)
    with pytest.raises(StatsRequestError, match="after the as-of"):
        service.snapshot(MATCH_ID, as_of_seq, window, [{"subject": TEAM, "metrics": ["passes"]}])
    with pytest.raises(StatsRequestError, match="after the as-of"):
        service.recompute(TEAM, "passes", window, as_of_seq)


def test_a_window_may_end_at_the_contract_maximum(fixture_events):
    events = copy.deepcopy(fixture_events)
    events[-1]["match_time_ms"] = 10_800_000  # MatchTimeMs maximum in common.schema.json
    window = {"from_ms": 0, "to_ms": events[-1]["match_time_ms"]}
    service = StatsService(events)
    doc = service.snapshot(
        MATCH_ID, len(events), window, [{"subject": TEAM, "metrics": ["passes"]}]
    )
    assert doc["window"] == window
    assert contracts.validate_snapshot(doc) == []
    assert contracts.check_snapshots([doc], events) == []
