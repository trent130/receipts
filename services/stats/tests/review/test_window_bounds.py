"""Review tests for task 1: the requested window must be the window that is used.

Every snapshot/recompute request in the lane's own tests uses ``from_ms = 0`` and
``to_ms = match_time_ms(as_of_seq)``, so a bug that ignored either bound would still pass
``make accept-stats``. These tests pin a strict sub-interval of the as-of prefix, the
one-millisecond as-of boundary, and the contract's maximum match time.
"""

from __future__ import annotations

import copy

import pytest
import stats_ref
import validate as contracts
from stats.service import StatsRequestError, StatsService

MATCH_ID = "ngt-ald-demo01"
TEAM = {"entity_type": "team", "entity_id": "t_ngt"}


def _whole_prefix(events: list[dict], as_of_seq: int) -> dict[str, int]:
    return {"from_ms": 0, "to_ms": events[as_of_seq - 1]["match_time_ms"]}


@pytest.mark.parametrize(
    ("as_of_seq", "window"),
    [
        (15, {"from_ms": 0, "to_ms": 8000}),
        (15, {"from_ms": 8000, "to_ms": 20500}),
        (15, {"from_ms": 12000, "to_ms": 20500}),
        (9, {"from_ms": 1200, "to_ms": 3400}),
    ],
)
def test_snapshot_uses_the_requested_window(fixture_events, as_of_seq, window):
    service = StatsService(fixture_events)
    metrics = ["passes", "possession_pct", "control_index"]
    doc = service.snapshot(
        MATCH_ID, as_of_seq, window, [{"subject": TEAM, "metrics": metrics}]
    )

    assert doc["window"] == window
    assert contracts.validate_snapshot(doc) == []
    assert contracts.check_snapshots([doc], fixture_events) == []

    ctx = stats_ref.StatsContext(fixture_events, as_of_seq)
    got = doc["entities"][0]["metrics"]
    expected = {metric: ctx.metric(TEAM, metric, window) for metric in got}
    assert got == expected

    # The chosen windows are strict sub-intervals, so at least one value must differ
    # from the whole-prefix window. A service that ignored from_ms or to_ms would
    # produce the whole-prefix values and fail here.
    whole = _whole_prefix(fixture_events, as_of_seq)
    whole_values = {metric: ctx.metric(TEAM, metric, whole) for metric in got}
    assert got != whole_values


@pytest.mark.parametrize(
    ("as_of_seq", "window", "metric"),
    [
        (15, {"from_ms": 0, "to_ms": 8000}, "passes"),
        (15, {"from_ms": 8000, "to_ms": 20500}, "passes"),
        (15, {"from_ms": 12000, "to_ms": 20500}, "possession_pct"),
        (9, {"from_ms": 1200, "to_ms": 3400}, "possession_pct"),
    ],
)
def test_recompute_uses_the_requested_window(fixture_events, as_of_seq, window, metric):
    service = StatsService(fixture_events)
    result = service.recompute(TEAM, metric, window, as_of_seq)

    ctx = stats_ref.StatsContext(fixture_events, as_of_seq)
    expected = ctx.metric(TEAM, metric, window)
    assert expected is not None
    assert result == {"value": expected, "stats_engine_version": stats_ref.STATS_ENGINE_VERSION}

    whole = _whole_prefix(fixture_events, as_of_seq)
    assert result["value"] != ctx.metric(TEAM, metric, whole)


@pytest.mark.parametrize(
    ("as_of_seq", "as_of_time"),
    [(4, 1200), (9, 8000), (15, 20500), (16, 2820000)],
)
def test_one_millisecond_after_the_as_of_event_is_rejected(
    fixture_events, as_of_seq, as_of_time
):
    service = StatsService(fixture_events)
    window = {"from_ms": 0, "to_ms": as_of_time + 1}
    with pytest.raises(StatsRequestError, match="after the as-of"):
        service.snapshot(
            MATCH_ID, as_of_seq, window, [{"subject": TEAM, "metrics": ["passes"]}]
        )
    with pytest.raises(StatsRequestError, match="after the as-of"):
        service.recompute(TEAM, "passes", window, as_of_seq)


def test_window_may_end_at_the_contract_maximum(fixture_events):
    events = copy.deepcopy(fixture_events)
    # MatchTimeMs maximum in common.schema.json.
    events[-1]["match_time_ms"] = 10_800_000
    service = StatsService(events)
    window = {"from_ms": 0, "to_ms": 10_800_000}
    doc = service.snapshot(
        MATCH_ID, len(events), window, [{"subject": TEAM, "metrics": ["passes"]}]
    )
    assert doc["window"] == window
    assert contracts.validate_snapshot(doc) == []
    assert contracts.check_snapshots([doc], events) == []
