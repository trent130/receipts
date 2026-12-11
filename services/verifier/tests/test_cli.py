from __future__ import annotations

import copy
import json

import pytest
import validate
from verifier.__main__ import main


def _write(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")
    return str(path)


def test_check_cli_writes_verdicts_that_validate(tmp_path, valid_dir):
    out = tmp_path / "verdicts.json"

    code = main(
        [
            "check",
            "--events",
            str(valid_dir / "match_stream.jsonl"),
            "--claims",
            str(valid_dir / "claims.json"),
            "--snapshots",
            str(valid_dir / "snapshots.json"),
            "--out",
            str(out),
        ]
    )

    assert code == 0
    events = [
        json.loads(line)
        for line in (valid_dir / "match_stream.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    claims = json.loads((valid_dir / "claims.json").read_text(encoding="utf-8"))
    snapshots = json.loads((valid_dir / "snapshots.json").read_text(encoding="utf-8"))
    verdicts = json.loads(out.read_text(encoding="utf-8"))
    assert len(verdicts) == len(claims)
    assert validate.validate_all(
        events, claims=claims, verdicts=verdicts, snapshots=snapshots
    ) == []


def test_eval_cli_writes_a_report_and_enforces_the_gates(tmp_path, eval_manifest, valid_dir):
    out = tmp_path / "eval.json"

    code = main(
        [
            "eval",
            "--manifest",
            str(eval_manifest),
            "--snapshots",
            str(valid_dir / "snapshots.json"),
            "--out",
            str(out),
        ]
    )

    assert code == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["gates"]["deterministic_catch_rate"] == 1.0
    assert report["gates"]["clean_false_reject_rate"] == 0.0
    assert report["judge_class"]["total"] == 2


def test_check_cli_rejects_an_invalid_claim(tmp_path, valid_dir):
    claims = json.loads((valid_dir / "claims.json").read_text(encoding="utf-8"))
    claims[0]["claim_id"] = "not-a-claim-id"
    claims_path = _write(tmp_path / "claims.json", claims)

    with pytest.raises(SystemExit):
        main(
            [
                "check",
                "--events",
                str(valid_dir / "match_stream.jsonl"),
                "--claims",
                claims_path,
                "--out",
                str(tmp_path / "verdicts.json"),
            ]
        )


def test_check_cli_rejects_an_empty_stream(tmp_path, valid_dir):
    """F14: an empty stream is a clean CLI error, not a traceback."""
    empty = tmp_path / "empty.jsonl"
    empty.write_text("", encoding="utf-8")

    with pytest.raises(SystemExit):
        main(
            [
                "check",
                "--events",
                str(empty),
                "--claims",
                str(valid_dir / "claims.json"),
                "--out",
                str(tmp_path / "verdicts.json"),
            ]
        )


def test_check_cli_reports_a_claim_at_the_attempt_limit(tmp_path, valid_dir, capsys):
    """F21: the CLI reports the attempt cap instead of a traceback."""
    claims = json.loads((valid_dir / "claims.json").read_text(encoding="utf-8"))
    base = claims[4]
    previous = base["supersedes"]
    for index in range(1, 11):
        claim = copy.deepcopy(base)
        claim["claim_id"] = f"cl_{900 + index:07d}"
        claim["supersedes"] = previous
        claims.append(claim)
        previous = claim["claim_id"]
    claims_path = _write(tmp_path / "claims.json", claims)

    code = main(
        [
            "check",
            "--events",
            str(valid_dir / "match_stream.jsonl"),
            "--claims",
            claims_path,
            "--out",
            str(tmp_path / "verdicts.json"),
        ]
    )

    assert code == 1
    assert "FAIL" in capsys.readouterr().err


def test_bench_cli_reports_the_deterministic_path(valid_dir):
    code = main(
        [
            "bench",
            "--events",
            str(valid_dir / "match_stream.jsonl"),
            "--claims",
            str(valid_dir / "claims.json"),
            "--claim-id",
            "cl_0000002",
        ]
    )

    assert code == 0
