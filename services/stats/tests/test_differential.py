"""Differential and contract coverage against the frozen stats reference.

Requirement 6.1: random subjects, metrics, windows and ``as_of_seq`` values are
compared with ``stats_ref`` directly, with no tolerated difference (both sides call
the same reference formula, so values must be exactly equal, not merely rounded).
Requirement 6.2: the demo match's CLI output passes ``validate.py``.
"""

from __future__ import annotations

import json
import random

import pytest
import stats_ref
import validate as contracts
from stats import StatsRequestError, StatsService
from stats.__main__ import main as stats_main
from support import ROOT, load_jsonl

DEMO = ROOT / "tests" / "golden" / "demo-20min.jsonl"


@pytest.fixture(scope="module")
def demo_events() -> list[dict]:
    return load_jsonl(DEMO)


def _subjects(events: list[dict]) -> list[dict]:
    meta = events[0]["payload"]
    return (
        [
            {"entity_type": "team", "entity_id": team["team_id"]}
            for team in meta["teams"]
        ]
        + [
            {"entity_type": "player", "entity_id": player["player_id"]}
            for player in meta["players"]
        ]
        + [{"entity_type": "match", "entity_id": events[0]["match_id"]}]
    )


def _metrics(rng: random.Random, entity_type: str) -> list[str]:
    allowed = sorted(
        metric
        for metric, types in contracts.METRIC_SCOPE.items()
        if entity_type in types
    )
    return rng.sample(allowed, rng.randint(1, min(3, len(allowed))))


def test_one_thousand_random_requests_match_stats_ref(demo_events):
    service = StatsService(demo_events)
    rng = random.Random(20261011)
    subjects = _subjects(demo_events)
    checked = 0
    while checked < 1_000:
        as_of = rng.randint(2, len(demo_events))
        as_of_ms = demo_events[as_of - 1]["match_time_ms"]
        if as_of_ms <= 0:
            continue
        from_ms = rng.randint(0, as_of_ms - 1)
        to_ms = rng.randint(from_ms + 1, as_of_ms)
        window = {"from_ms": from_ms, "to_ms": to_ms}
        requests = [
            {"subject": subject, "metrics": _metrics(rng, subject["entity_type"])}
            for subject in rng.sample(subjects, rng.randint(1, 4))
        ]
        context = stats_ref.StatsContext(demo_events, as_of)
        try:
            document = service.snapshot(service.match_id, as_of, window, requests)
        except StatsRequestError:
            # The engine refuses only when nothing at all is defined; the reference
            # must agree that every requested value is undefined for this window.
            assert all(
                context.metric(request["subject"], metric, window) is None
                for request in requests
                for metric in request["metrics"]
            )
            checked += 1
            continue
        assert contracts.validate_snapshot(document) == []
        emitted = {
            (entity["subject"]["entity_type"], entity["subject"]["entity_id"]): entity[
                "metrics"
            ]
            for entity in document["entities"]
        }
        for request in requests:
            subject = request["subject"]
            values = emitted.get((subject["entity_type"], subject["entity_id"]))
            for metric in request["metrics"]:
                expected = context.metric(subject, metric, window)
                if expected is None:
                    assert values is None or metric not in values
                else:
                    assert values is not None and metric in values
                    assert values[metric] == expected
        checked += 1


def test_demo_match_cli_output_passes_the_validator(tmp_path, demo_events):
    snapshots_path = tmp_path / "snapshots.json"
    state_path = tmp_path / "state.json"
    assert (
        stats_main(
            [
                "--events",
                str(DEMO),
                "--snapshots-out",
                str(snapshots_path),
                "--state-out",
                str(state_path),
            ]
        )
        == 0
    )
    snapshots = json.loads(snapshots_path.read_text(encoding="utf-8"))
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert len(snapshots) == 2
    assert state["snapshot_id"] in {snapshot["snapshot_id"] for snapshot in snapshots}
    assert contracts.validate_all(demo_events, snapshots=snapshots, state=state) == []


def test_cli_reports_a_zero_length_match_without_a_traceback(
    tmp_path, capsys, demo_events
):
    events_path = tmp_path / "kickoff.jsonl"
    events_path.write_text(json.dumps(demo_events[0]) + "\n", encoding="utf-8")
    result = stats_main(
        [
            "--events",
            str(events_path),
            "--snapshots-out",
            str(tmp_path / "snapshots.json"),
            "--state-out",
            str(tmp_path / "state.json"),
        ]
    )
    captured = capsys.readouterr()
    assert result == 1
    assert captured.err.startswith("stats: ")
    assert "Traceback" not in captured.err
    assert not (tmp_path / "snapshots.json").exists()
    assert not (tmp_path / "state.json").exists()


def test_rejects_a_window_end_just_after_the_as_of_event(demo_events):
    service = StatsService(demo_events)
    as_of = next(
        index
        for index in range(1, len(demo_events) + 1)
        if demo_events[index - 1]["match_time_ms"] > 0
    )
    as_of_ms = demo_events[as_of - 1]["match_time_ms"]
    team_id = service.teams[0]
    with pytest.raises(StatsRequestError, match="after the as-of"):
        service.snapshot(
            service.match_id,
            as_of,
            {"from_ms": 0, "to_ms": as_of_ms + 1},
            [
                {
                    "subject": {"entity_type": "team", "entity_id": team_id},
                    "metrics": ["goals"],
                }
            ],
        )
