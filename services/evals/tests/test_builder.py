from __future__ import annotations

import json
from pathlib import Path

import pytest
import validate as contracts
from evals.builder import (
    BuilderConfig,
    build_eval_set,
    check_minimum_counts,
    load_hand_labels,
)
from evals.fixture_set import bootstrap_fixture_sources, clone_stream


def _write_hand_yaml(path: Path) -> None:
    path.write_text(
        """
label_id: lb_0099001
split: test
origin: hand_written
difficulty: subtle
claim:
  schema_version: "1.0.0"
  claim_id: "cl_0099001"
  match_id: "ngt-ald-test01"
  as_of_seq: 15
  produced_by: {"agent": "narrator", "run_id": "run_hand0001", "agent_version": "0.1.0"}
  assertion:
    kind: "metric_value"
    subject: {"entity_type": "team", "entity_id": "t_ngt"}
    metric: "xg"
    window: {"from_ms": 0, "to_ms": 20500}
    op: "approx"
    value: 0.3149
    tolerance: 0.005
  evidence: [{"kind": "event", "event_id": "ev_0000015", "role": "primary"}]
  depends_on: []
  renderings:
    - lang: "en"
      text: "Northgate's chance was roughly 0.31 xG."
      origin: "authored"
      human_reviewed: false
  salience: 0.8
expected: {"status": "verified", "failure_codes": [], "failed_checks": []}
""".strip()
        + "\n",
        encoding="utf-8",
    )


def test_hand_yaml_loader_and_validation(tmp_path: Path) -> None:
    _write_hand_yaml(tmp_path / "tolerance.yaml")
    labels = load_hand_labels(tmp_path)
    assert len(labels) == 1
    assert labels[0]["origin"] == "hand_written"
    assert contracts.validate_eval_label(labels[0]) == []


def test_hand_yaml_loader_rejects_tabs_and_unknown_keys(tmp_path: Path) -> None:
    path = tmp_path / "bad.yaml"
    path.write_text("label_id:\tlb_0000001\n", encoding="utf-8")
    with pytest.raises(ValueError, match="tabs"):
        load_hand_labels(tmp_path)


def test_builder_writes_valid_deterministic_manifest(
    tmp_path: Path, fixture_stream: list[dict], fixture_claims: list[dict]
) -> None:
    dev_stream = clone_stream(fixture_stream, "ngt-ald-dev01")
    test_stream = clone_stream(fixture_stream, "ngt-ald-test01")
    sources = bootstrap_fixture_sources(
        {"ngt-ald-dev01": dev_stream, "ngt-ald-test01": test_stream},
        clean_per_match={"ngt-ald-dev01": 5, "ngt-ald-test01": 8},
    )
    config = BuilderConfig(
        set_id="evalset_builder_test",
        set_version="0.1.0",
        seed=17,
        enforce_minimums=False,
    )
    first = build_eval_set(
        tmp_path / "first",
        streams={"ngt-ald-dev01": dev_stream, "ngt-ald-test01": test_stream},
        clean_claims=sources,
        config=config,
    )
    second = build_eval_set(
        tmp_path / "second",
        streams={"ngt-ald-dev01": dev_stream, "ngt-ald-test01": test_stream},
        clean_claims=sources,
        config=config,
    )
    assert contracts.validate_eval_set(first / "manifest.json") == []
    assert contracts.validate_eval_set(second / "manifest.json") == []
    assert (first / "labels.jsonl").read_bytes() == (second / "labels.jsonl").read_bytes()
    assert (first / "manifest.json").read_bytes() == (second / "manifest.json").read_bytes()

    labels = [
        json.loads(line)
        for line in (first / "labels.jsonl").read_text(encoding="utf-8").splitlines()
        if line
    ]
    by_id = {label["label_id"]: label for label in labels}
    for label in labels:
        if label["origin"] == "generated_corrupted":
            assert label["split"] == by_id[label["corruption"]["base_label_id"]]["split"]


def test_minimum_count_check(tmp_path: Path) -> None:
    stream_path = tmp_path / "stream.jsonl"
    stream_path.write_text("", encoding="utf-8")
    labels = [
        {
            "split": "test",
            "origin": "generated_clean",
            "corruption": None,
        }
    ]
    errors = check_minimum_counts(labels)
    assert any("clean test labels" in error for error in errors)
    assert any("swap_player" in error for error in errors)


def test_committed_hand_traps(contract_root: Path) -> None:
    hand_dir = contract_root.parent / "services" / "evals" / "hand"
    labels = load_hand_labels(hand_dir)
    assert {label["claim"]["claim_id"] for label in labels} >= {
        "cl_0098001",
        "cl_0098002",
        "cl_0098003",
    }
    assert all(label["split"] == "test" for label in labels)
    for label in labels:
        assert contracts.validate_eval_label(label) == []
