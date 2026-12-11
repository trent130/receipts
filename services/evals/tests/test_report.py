from __future__ import annotations

from pathlib import Path

from evals.harness import run_harness
from evals.report import deterministic_operator, write_report
from evals.testing import ExactVerifier


def test_report_contains_versions_tables_and_failures(tmp_path: Path, contract_root: Path) -> None:
    manifest = contract_root / "examples" / "eval" / "manifest.json"
    run = run_harness(
        manifest,
        ExactVerifier(version="2.3.4"),
        split="test",
        verifier_version="2.3.4",
    )
    report = write_report(run, tmp_path / "eval-report.md")
    text = report.read_text(encoding="utf-8")
    assert "set version" in text.lower()
    assert "2.3.4" in text
    assert "per-operator" in text.lower()
    assert "deterministic-class" in text.lower()
    assert "judge-class" in text.lower()
    assert "failure" in text.lower()
    assert deterministic_operator("cite_future_event")
    assert not deterministic_operator("drift_translation")


def test_report_renders_dev_and_test_tables(tmp_path: Path, contract_root: Path) -> None:
    manifest = contract_root / "examples" / "eval" / "manifest.json"
    dev = run_harness(manifest, ExactVerifier(version="2.3.4"), split="dev")
    test = run_harness(
        manifest,
        ExactVerifier(version="2.3.4"),
        split="test",
        verifier_version="2.3.4",
    )
    dev.freeze_note = "test split moved from set_version 0.1.0 to 0.2.0"
    report = write_report([dev, test], tmp_path / "eval-report.md")
    text = report.read_text(encoding="utf-8")
    assert "## Split `dev`" in text
    assert "## Split `test`" in text
    assert text.count("Per-operator Results") == 2
    assert "## Operator classes" in text
    assert "Freeze note: test split moved" in text
    assert "| generated_clean | clean |" in text
    assert "`embellish_rendering`" in text


def test_report_is_byte_deterministic(tmp_path: Path, contract_root: Path) -> None:
    manifest = contract_root / "examples" / "eval" / "manifest.json"
    run = run_harness(manifest, ExactVerifier(), split="dev")
    first = write_report(run, tmp_path / "a.md").read_bytes()
    second = write_report(run, tmp_path / "b.md").read_bytes()
    assert first == second
