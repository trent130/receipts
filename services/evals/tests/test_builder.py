from __future__ import annotations

import copy
import hashlib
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
from evals.mutator.operators import OPERATORS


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

    manifest = json.loads((first / "manifest.json").read_text(encoding="utf-8"))
    assert (
        manifest["labels_sha256"]
        == hashlib.sha256((first / "labels.jsonl").read_bytes()).hexdigest()
    )
    for stream in manifest["streams"]:
        path = first / "streams" / f"{stream['match_id']}.jsonl"
        assert stream["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
        assert stream["event_count"] == len(path.read_text(encoding="utf-8").splitlines())

    labels = [
        json.loads(line)
        for line in (first / "labels.jsonl").read_text(encoding="utf-8").splitlines()
        if line
    ]
    by_id = {label["label_id"]: label for label in labels}
    split_by_match: dict[str, set[str]] = {}
    for label in labels:
        split_by_match.setdefault(label["claim"]["match_id"], set()).add(label["split"])
        if label["origin"] == "generated_corrupted":
            assert label["split"] == by_id[label["corruption"]["base_label_id"]]["split"]
    assert all(len(splits) == 1 for splits in split_by_match.values())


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


def test_built_set_includes_hand_traps(tmp_path: Path, fixture_stream: list[dict]) -> None:
    hand = tmp_path / "hand"
    hand.mkdir()
    _write_hand_yaml(hand / "tolerance.yaml")
    streams = {
        "ngt-ald-dev01": clone_stream(fixture_stream, "ngt-ald-dev01"),
        "ngt-ald-test01": clone_stream(fixture_stream, "ngt-ald-test01"),
    }
    sources = bootstrap_fixture_sources(streams, clean_per_match={"ngt-ald-test01": 5})
    root = build_eval_set(
        tmp_path / "set",
        streams=streams,
        clean_claims=sources,
        config=BuilderConfig(seed=3, enforce_minimums=False, hand_dir=hand, max_per_operator=2),
    )
    assert contracts.validate_eval_set(root / "manifest.json") == []
    labels = [
        json.loads(line)
        for line in (root / "labels.jsonl").read_text(encoding="utf-8").splitlines()
        if line
    ]
    hand_labels = [label for label in labels if label["origin"] == "hand_written"]
    assert [label["label_id"] for label in hand_labels] == ["lb_0099001"]
    assert hand_labels[0]["split"] == "test"


def _rich_claims(base: dict, match_id: str, number: int) -> tuple[list[dict], int]:
    """Claims that every corruption operator can apply to, with unique ids."""
    window = base["assertion"]["window"]
    middle = (window["from_ms"] + window["to_ms"]) // 2

    def fresh(template: dict) -> dict:
        nonlocal number
        claim = copy.deepcopy(template)
        claim["match_id"] = match_id
        claim["claim_id"] = f"cl_{number:07d}"
        number += 1
        return claim

    comparison = copy.deepcopy(base)
    comparison["assertion"] = {
        "kind": "metric_comparison",
        "metric": "xg",
        "window": copy.deepcopy(window),
        "left": {"entity_type": "team", "entity_id": "t_ngt"},
        "right": {"entity_type": "team", "entity_id": "t_ald"},
        "relation": "greater",
    }
    comparison["renderings"] = [
        {
            "lang": "en",
            "text": "Northgate had greater xG than Aldermoor.",
            "origin": "authored",
            "human_reviewed": False,
        }
    ]
    trend = copy.deepcopy(base)
    trend["assertion"] = {
        "kind": "metric_trend",
        "subject": {"entity_type": "team", "entity_id": "t_ngt"},
        "metric": "possession_pct",
        "baseline_window": {"from_ms": window["from_ms"], "to_ms": middle},
        "comparison_window": {"from_ms": middle, "to_ms": window["to_ms"]},
        "direction": "increase",
    }
    trend["renderings"] = [
        {
            "lang": "en",
            "text": "Northgate's possession increased.",
            "origin": "authored",
            "human_reviewed": False,
        }
    ]
    cause = copy.deepcopy(base)
    cause["assertion"]["window"] = {"from_ms": window["from_ms"], "to_ms": middle}
    effect = copy.deepcopy(base)
    effect["assertion"]["window"] = copy.deepcopy(window)
    cause, effect = fresh(cause), fresh(effect)
    causal = copy.deepcopy(base)
    causal["assertion"] = {
        "kind": "causal_explanation",
        "cause_claim_id": cause["claim_id"],
        "effect_claim_id": effect["claim_id"],
        "mechanism": "The chance followed the pressure.",
    }
    causal["evidence"] = []
    causal["depends_on"] = [cause["claim_id"], effect["claim_id"]]
    causal["as_of_seq"] = max(base["as_of_seq"], cause["as_of_seq"], effect["as_of_seq"])
    causal["renderings"] = [
        {
            "lang": "en",
            "text": "That pressure is why the chance happened.",
            "origin": "authored",
            "human_reviewed": False,
        }
    ]
    return [fresh(comparison), fresh(trend), cause, effect, fresh(causal)], number


def test_builder_reaches_the_contract_minimums(tmp_path: Path, fixture_stream: list[dict]) -> None:
    streams = {
        "ngt-ald-dev01": clone_stream(fixture_stream, "ngt-ald-dev01"),
        "ngt-ald-test01": clone_stream(fixture_stream, "ngt-ald-test01"),
    }
    # Every clean claim comes from the test match, so the per-operator cap applies
    # to the test split only and the build stays fast.
    claims = bootstrap_fixture_sources(streams, clean_per_match={"ngt-ald-test01": 240})[
        "ngt-ald-test01"
    ]
    number = max(int(item["claim_id"].removeprefix("cl_")) for item in claims) + 1
    for _ in range(40):
        extras, number = _rich_claims(claims[0], "ngt-ald-test01", number)
        claims.extend(extras)
    sources = {"ngt-ald-test01": claims}
    root = build_eval_set(
        tmp_path / "set",
        streams=streams,
        clean_claims=sources,
        config=BuilderConfig(seed=7, enforce_minimums=True, max_per_operator=25),
    )
    labels = [
        json.loads(line)
        for line in (root / "labels.jsonl").read_text(encoding="utf-8").splitlines()
        if line
    ]
    assert check_minimum_counts(labels) == []
    test_clean = [
        label
        for label in labels
        if label["split"] == "test"
        and label["origin"] == "generated_clean"
        and label["expected"]["status"] == "verified"
    ]
    assert len(test_clean) >= 150
    per_operator: dict[str, int] = {}
    for label in labels:
        if label["split"] == "test" and label["origin"] == "generated_corrupted":
            operator = label["corruption"]["operator"]
            per_operator[operator] = per_operator.get(operator, 0) + 1
    assert set(per_operator) == set(OPERATORS)
    assert all(count >= 25 for count in per_operator.values())
    assert contracts.validate_eval_set(root / "manifest.json") == []


def test_committed_hand_traps_form_a_valid_test_set(
    tmp_path: Path, fixture_stream: list[dict]
) -> None:
    hand_dir = Path(__file__).resolve().parents[1] / "hand"
    streams = {
        "ngt-ald-demo01": fixture_stream,
        "ngt-ald-extra01": clone_stream(fixture_stream, "ngt-ald-extra01"),
    }
    root = build_eval_set(
        tmp_path / "set",
        streams=streams,
        clean_claims={},
        config=BuilderConfig(enforce_minimums=False, hand_dir=hand_dir),
    )
    assert contracts.validate_eval_set(root / "manifest.json") == []
    labels = [
        json.loads(line)
        for line in (root / "labels.jsonl").read_text(encoding="utf-8").splitlines()
        if line
    ]
    assert len(labels) == 3
    assert all(label["split"] == "test" for label in labels)


def test_fixture_claim_numbers_are_stable_seven_digit_ids(
    fixture_stream: list[dict],
) -> None:
    from evals.fixture_set import _claim_number

    match_ids = ("ngt-ald-dev01", "ngt-ald-test01", "zzz-test", "x" * 64)
    numbers = [_claim_number(match_id) for match_id in match_ids]
    assert len(set(numbers)) == len(numbers)
    for number in numbers:
        assert 1_000_000 <= number <= 8_999_999
        assert len(str(number)) == 7
    # sha256-based, so stable across processes (Python's str hash is salted).
    assert _claim_number(match_ids[0]) == numbers[0]
    claims = bootstrap_fixture_sources(
        {"zzz-test": fixture_stream}, clean_per_match={"zzz-test": 160}
    )["zzz-test"]
    assert len({claim["claim_id"] for claim in claims}) == len(claims)
    assert all(len(claim["claim_id"]) == 10 for claim in claims)  # cl_ + 7 digits
