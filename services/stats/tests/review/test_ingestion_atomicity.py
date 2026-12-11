"""Review tests for the round-1 fix: ingestion must be atomic and fail closed.

``StatsService.extend`` validates metadata in ``_read_metadata`` after it has already
extended ``self._events`` and set ``self._match_id``. A metadata rejection therefore
leaves a half-ingested service that cannot accept a valid stream afterwards. The same
guard also compares ``side`` values with ``sorted`` before checking their types, so a
trusted-path (``validate=False``) metadata entry with a non-string side leaks a
``TypeError`` instead of the contract error.
"""

from __future__ import annotations

import copy

import pytest
from stats.service import StatsService
from stats.stream import StreamValidationError

MATCH_ID = "ngt-ald-demo01"


def _duplicate_team_stream(events: list[dict]) -> list[dict]:
    """A stream that passes the frozen checkers but fails the service's new guard."""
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


@pytest.mark.parametrize("validate", [True, False])
def test_failed_extend_does_not_commit_events(fixture_events, validate):
    service = StatsService()
    hostile = _duplicate_team_stream(fixture_events)

    with pytest.raises(StreamValidationError):
        service.extend(hostile, validate=validate)

    assert service.events == []
    # The service must still accept the valid stream after the rejected append.
    service.extend(fixture_events, validate=validate)
    assert service.match_id == MATCH_ID
    assert len(service.events) == len(fixture_events)


def test_metadata_with_non_string_side_raises_stream_error(fixture_events):
    events = copy.deepcopy(fixture_events)
    events[0]["payload"]["teams"][0]["side"] = 1

    with pytest.raises(StreamValidationError):
        StatsService(events, validate=False)
