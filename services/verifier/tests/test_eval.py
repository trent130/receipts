from __future__ import annotations

import hashlib
import json

import pytest
from verifier.eval import evaluate_manifest

from .helpers import FixtureProvider, fixture_llm


def test_example_eval_set_meets_deterministic_and_clean_gates(eval_manifest, snapshots):
    provider = FixtureProvider()

    report = evaluate_manifest(
        eval_manifest,
        snapshots=snapshots,
        llm_factory=lambda: fixture_llm(provider),
    )

    assert report["gates"]["deterministic_catch_rate"] == 1.0
    assert report["gates"]["clean_false_reject_rate"] == 0.0
    assert report["counts"]["pending"] == 0
    assert report["counts"]["mismatched"] == 0
    assert report["judge_class"] == {"caught": 2, "total": 2}
    verdict_ids = [verdict["verdict_id"] for verdict in report["verdicts"]]
    assert len(verdict_ids) == len(set(verdict_ids))


def test_eval_without_a_judge_still_meets_the_deterministic_gates(eval_manifest, snapshots):
    report = evaluate_manifest(eval_manifest, snapshots=snapshots, llm_factory=None)

    assert report["gates"]["deterministic_catch_rate"] == 1.0
    assert report["gates"]["clean_false_reject_rate"] == 0.0
    assert report["counts"]["pending"] == 0
    # One drift label is still caught by the deterministic number pre-pass; wording is not.
    assert report["judge_class"] == {"caught": 1, "total": 2}
    assert report["counts"]["mismatched"] == 2


@pytest.mark.parametrize("field", ["labels_sha256", "label_count"])
def test_eval_rejects_a_tampered_manifest(tmp_path, eval_manifest, field):
    """F10: manifest pins are enforced before evaluating."""
    (tmp_path / "eval").mkdir()
    (tmp_path / "valid").mkdir()
    labels = eval_manifest.parent / "labels.jsonl"
    (tmp_path / "eval" / labels.name).write_text(
        labels.read_text(encoding="utf-8"), encoding="utf-8"
    )
    stream = eval_manifest.parent.parent / "valid" / "match_stream.jsonl"
    (tmp_path / "valid" / stream.name).write_text(
        stream.read_text(encoding="utf-8"), encoding="utf-8"
    )
    manifest = json.loads(eval_manifest.read_text(encoding="utf-8"))
    manifest[field] = "0" * 64 if field == "labels_sha256" else manifest[field] + 1
    tampered = tmp_path / "eval" / "manifest.json"
    tampered.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ValueError, match="invalid eval set"):
        evaluate_manifest(tampered)


def test_eval_rejects_a_label_for_an_unknown_stream(tmp_path, eval_manifest):
    """F22: labels must reference a stream the manifest lists."""
    (tmp_path / "eval").mkdir()
    (tmp_path / "valid").mkdir()
    labels = [
        json.loads(line)
        for line in (eval_manifest.parent / "labels.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    labels[0]["claim"]["match_id"] = "unknown-match"
    labels_text = "\n".join(json.dumps(label) for label in labels) + "\n"
    (tmp_path / "eval" / "labels.jsonl").write_text(labels_text, encoding="utf-8")
    stream = eval_manifest.parent.parent / "valid" / "match_stream.jsonl"
    (tmp_path / "valid" / stream.name).write_text(
        stream.read_text(encoding="utf-8"), encoding="utf-8"
    )
    manifest = json.loads(eval_manifest.read_text(encoding="utf-8"))
    manifest["labels_sha256"] = hashlib.sha256(labels_text.encode("utf-8")).hexdigest()
    (tmp_path / "eval" / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ValueError, match="is not in the manifest"):
        evaluate_manifest(tmp_path / "eval" / "manifest.json")
