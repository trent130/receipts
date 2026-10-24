"""Review tests for task 1: hostile-but-contract-accepted input.

The frozen validators are the acceptance test, but they have two gaps that let a
malformed stream reach the engine: duplicate team ids in the metadata pass
``check_event_stream`` and make ``stats_ref``'s ``opponent()`` raise StopIteration,
and non-finite JSON numbers (NaN) pass both schema and semantic checks and reach a
snapshot, which is then not strict JSON. The loader also splits a valid JSONL line on
Unicode line separators. The service must fail closed at its own boundary.
"""

from __future__ import annotations

import copy
import json

import pytest
import validate as contracts
from stats.service import StatsDocumentError, StatsRequestError, StatsService
from stats.stream import StreamValidationError, load_events

MATCH_ID = "ngt-ald-demo01"
TEAM = {"entity_type": "team", "entity_id": "t_ngt"}


def _duplicate_team_stream(events: list[dict]) -> list[dict]:
    """Make both metadata teams the same team_id while keeping one home/one away.

    ``check_event_stream`` compares the set of team ids and the set of sides
    separately, so this passes: the id set has one element and the side set has two.
    The first eleven players stay starters, so the single team still has eleven.
    """
    hostile = copy.deepcopy(events)
    meta = hostile[0]["payload"]
    home = meta["teams"][0]["team_id"]
    away = meta["teams"][1]["team_id"]
    meta["teams"][1]["team_id"] = home
    for index, player in enumerate(meta["players"]):
        if player["team_id"] == away:
            player["team_id"] = home
        player["starter"] = index < 11
    for event in hostile:
        if event.get("team_id") == away:
            event["team_id"] = home
        payload = event.get("payload")
        if isinstance(payload, dict) and payload.get("previous_team_id") == away:
            payload["previous_team_id"] = home
    return hostile


def test_duplicate_team_ids_are_rejected_at_ingestion(fixture_events):
    hostile = _duplicate_team_stream(fixture_events)
    # The frozen semantic checker misses the duplicate-id case; record that here so
    # this test fails for the service's missing guard, not for a fixture typo.
    assert contracts.validate_event(hostile[0]) == []
    assert contracts.check_event_stream(hostile) == []

    with pytest.raises(StreamValidationError):
        StatsService(hostile)


def test_duplicate_team_ids_do_not_leak_stopiteration(fixture_events):
    hostile = _duplicate_team_stream(fixture_events)
    try:
        service = StatsService(hostile)
    except StreamValidationError:
        return
    with pytest.raises((StatsRequestError, StatsDocumentError, StreamValidationError)):
        service.snapshot(
            MATCH_ID,
            len(hostile),
            {"from_ms": 0, "to_ms": hostile[-1]["match_time_ms"]},
            [{"subject": TEAM, "metrics": ["ppda"]}],
        )


def test_non_finite_metric_values_never_reach_a_document(fixture_events):
    bad = copy.deepcopy(fixture_events)
    bad[14]["payload"]["xg"] = float("nan")
    # Both frozen validators accept NaN because Python's jsonschema treats it as a
    # number and comparisons with NaN are false.
    assert contracts.validate_event(bad[14]) == []
    assert contracts.check_event_stream(bad) == []

    try:
        service = StatsService(bad)
        doc = service.snapshot(
            MATCH_ID,
            15,
            {"from_ms": 0, "to_ms": 20500},
            [{"subject": TEAM, "metrics": ["xg"]}],
        )
    except (StreamValidationError, StatsDocumentError, StatsRequestError):
        return

    # NaN is not a JSON number: a strict writer/reader pair must not see this document.
    json.dumps(doc, allow_nan=False)


def test_load_events_preserves_unicode_line_separators(fixture_events, tmp_path):
    events = copy.deepcopy(fixture_events)
    events[0]["payload"]["teams"][0]["name"] = "North\u2028gate FC"
    assert contracts.validate_event(events[0]) == []
    assert contracts.check_event_stream(events) == []

    path = tmp_path / "match.jsonl"
    path.write_text(
        "\n".join(json.dumps(event, ensure_ascii=False) for event in events) + "\n",
        encoding="utf-8",
    )
    assert load_events(path) == events
