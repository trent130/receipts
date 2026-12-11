"""The fixture world is loaded through the contract validator, or not at all."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from api.fixtures import DEFAULT_FIXTURE_DIR, FixtureError, latest_verdicts, load_world


def _copy_fixtures(tmp_path: Path) -> Path:
    target = tmp_path / "valid"
    shutil.copytree(DEFAULT_FIXTURE_DIR, target)
    return target


def test_loads_the_example_run(world):
    assert world.match_id == "ngt-ald-demo01"
    assert len(world.events) == 16
    assert len(world.claims) == 5
    assert len(world.verdicts) == 5
    assert len(world.overlays) == 6
    assert world.duration_ms == 2_820_000
    assert {t["team_id"] for t in world.teams} == {"t_ngt", "t_ald"}


def test_latest_verdict_wins_by_attempt(world):
    latest = latest_verdicts(world.verdicts)
    assert latest["cl_0000005"]["status"] == "verified"
    assert latest["cl_0000004"]["status"] == "rejected"


def test_verified_is_fail_closed(world):
    assert world.is_verified("cl_0000001")
    assert not world.is_verified("cl_0000004")  # rejected
    assert not world.is_verified("cl_missing")  # no verdict at all


def test_superseded_claims_are_known(world):
    assert world.superseded_ids() == {"cl_0000004"}


def test_missing_directory_is_an_error(tmp_path):
    with pytest.raises(FixtureError, match="missing"):
        load_world(tmp_path)


def test_invalid_document_fails_loudly(tmp_path):
    directory = _copy_fixtures(tmp_path)
    claims = json.loads((directory / "claims.json").read_text(encoding="utf-8"))
    claims[0]["assertion"]["metric"] = "not_a_metric"
    (directory / "claims.json").write_text(json.dumps(claims), encoding="utf-8")
    with pytest.raises(Exception) as excinfo:
        load_world(directory)
    assert "metric" in str(excinfo.value)


def test_empty_stream_is_a_fixture_error(tmp_path):
    directory = _copy_fixtures(tmp_path)
    (directory / "match_stream.jsonl").write_text("", encoding="utf-8")
    with pytest.raises(FixtureError, match="empty match stream"):
        load_world(directory)


def test_stream_without_metadata_is_a_fixture_error(tmp_path):
    directory = _copy_fixtures(tmp_path)
    lines = (directory / "match_stream.jsonl").read_text(encoding="utf-8").splitlines()
    (directory / "match_stream.jsonl").write_text("\n".join(lines[1:]) + "\n", encoding="utf-8")
    with pytest.raises(FixtureError, match="match_metadata"):
        load_world(directory)


def test_semantically_inconsistent_fixture_fails_loudly(tmp_path):
    directory = _copy_fixtures(tmp_path)
    verdicts = json.loads((directory / "verdicts.json").read_text(encoding="utf-8"))
    for verdict in verdicts:
        if verdict["claim_id"] == "cl_0000005":
            verdict["status"] = "rejected"
            verdict["failure_codes"] = ["wrong_value"]
            verdict["checks"][0]["status"] = "fail"
    (directory / "verdicts.json").write_text(json.dumps(verdicts), encoding="utf-8")
    with pytest.raises(FixtureError, match="contracts"):
        load_world(directory)
