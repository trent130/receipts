from __future__ import annotations

from evals.foundry import MirrorResult, dataset_rows, grade, mirror_results, mirror_run
from evals.harness import run_harness
from evals.testing import ExactVerifier


def _run(contract_root):
    return run_harness(
        contract_root / "examples" / "eval" / "manifest.json",
        ExactVerifier(version="1.0.0"),
        split="dev",
        verifier_version="1.0.0",
    )


def test_foundry_mirror_is_best_effort(contract_root) -> None:
    run = _run(contract_root)
    before = run.to_dict()

    def failing_upload(rows: list[dict]) -> str:
        raise RuntimeError("preview API unavailable")

    result = mirror_run(run, uploader=failing_upload)
    assert result.ok is False
    assert "preview API unavailable" in (result.error or "")
    assert run.to_dict() == before


def test_foundry_dataset_rows_and_evaluator(contract_root) -> None:
    run = _run(contract_root)
    rows = dataset_rows(run)
    assert len(rows) == len(run.outcomes)
    assert set(rows[0]) == {"label_id", "expected_status", "observed_status", "operator"}

    matching = {"expected_status": "rejected", "observed_status": "rejected"}
    mismatching = {"expected_status": "rejected", "observed_status": "verified"}
    assert grade(matching, {}) == 1.0
    assert grade(mismatching, {}) == 0.0
    assert grade({}, {"expected_status": "verified", "observed_status": "verified"}) == 1.0
    assert grade({}, {}) == 0.0


def test_foundry_mirror_uploads_rows(contract_root) -> None:
    run = _run(contract_root)
    seen: list[list[dict]] = []

    def upload(rows: list[dict]) -> str:
        seen.append(rows)
        return "https://foundry.example/runs/1"

    result = mirror_run(run, uploader=upload)
    assert result == MirrorResult(True, "https://foundry.example/runs/1")
    assert seen == [dataset_rows(run)]
    assert mirror_results([]).result == "not_configured"
