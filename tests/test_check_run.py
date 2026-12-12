"""FC-1 mitigation: the run checker rejects duplicate metadata teams."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.check_run import check_run, duplicate_team_errors  # noqa: E402

EXAMPLE_STREAM = ROOT / "contracts" / "examples" / "valid" / "match_stream.jsonl"


def _metadata_event() -> dict:
    return json.loads(EXAMPLE_STREAM.read_text(encoding="utf-8").splitlines()[0])


def test_a_clean_metadata_event_passes():
    assert duplicate_team_errors([_metadata_event()]) == []


def test_a_repeated_team_is_reported_with_match_and_seq():
    event = _metadata_event()
    event["payload"]["teams"][1] = copy.deepcopy(event["payload"]["teams"][0])
    errors = duplicate_team_errors([event])
    assert len(errors) == 1
    assert "duplicate team_id(s) ['t_ngt']" in errors[0]
    assert f"match {event['match_id']} seq {event['seq']}" in errors[0]
    assert "2 home/0 away" in errors[0]


def test_the_same_team_on_both_sides_is_a_duplicate():
    event = _metadata_event()
    event["payload"]["teams"][1]["team_id"] = event["payload"]["teams"][0]["team_id"]
    errors = duplicate_team_errors([event])
    assert len(errors) == 1
    assert "duplicate team_id(s)" in errors[0]


def test_check_run_fails_a_run_with_a_repeated_team(tmp_path):
    event = _metadata_event()
    event["payload"]["teams"][1] = copy.deepcopy(event["payload"]["teams"][0])
    (tmp_path / "events.jsonl").write_text(json.dumps(event) + "\n", encoding="utf-8")
    report = check_run(tmp_path, write=False)
    assert report["ok"] is False
    assert any("duplicate team_id(s)" in error for error in report["semantic_errors"])
