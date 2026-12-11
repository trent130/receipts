from __future__ import annotations

import json
from pathlib import Path

import pytest
from evals.builder import BuilderConfig, build_eval_set
from evals.fixture_set import bootstrap_fixture_sources, clone_stream
from evals.freeze import (
    FREEZE_FILE,
    FrozenSetChanged,
    check_frozen,
    freeze_set,
    manifest_identity,
)
from evals.harness import run_harness
from evals.testing import ExactVerifier


def _build(
    root: Path,
    fixture_stream: list[dict],
    *,
    clean_per_match: int = 5,
    seed: int = 17,
    set_version: str = "0.1.0",
    set_id: str = "evalset_freeze_test",
) -> Path:
    streams = {
        "ngt-ald-dev01": clone_stream(fixture_stream, "ngt-ald-dev01"),
        "ngt-ald-test01": clone_stream(fixture_stream, "ngt-ald-test01"),
    }
    sources = bootstrap_fixture_sources(
        streams,
        clean_per_match={
            "ngt-ald-dev01": clean_per_match,
            "ngt-ald-test01": clean_per_match,
        },
    )
    return build_eval_set(
        root,
        streams=streams,
        clean_claims=sources,
        config=BuilderConfig(
            set_id=set_id,
            set_version=set_version,
            seed=seed,
            enforce_minimums=False,
        ),
    )


def test_manifest_identity_pins_labels_and_streams(
    tmp_path: Path, fixture_stream: list[dict]
) -> None:
    root = _build(tmp_path / "set", fixture_stream)
    identity = manifest_identity(root / "manifest.json")
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    assert identity.set_id == "evalset_freeze_test"
    assert identity.set_version == "0.1.0"
    assert identity.labels_sha256 == manifest["labels_sha256"]
    assert dict(identity.streams) == {
        item["match_id"]: item["sha256"] for item in manifest["streams"]
    }


def test_freeze_rejects_an_in_place_change(tmp_path: Path, fixture_stream: list[dict]) -> None:
    root = _build(tmp_path / "set", fixture_stream)
    assert freeze_set(root / "manifest.json") == root / FREEZE_FILE
    assert check_frozen(root / "manifest.json") is None

    _build(root, fixture_stream, clean_per_match=6, seed=17)
    with pytest.raises(FrozenSetChanged, match="changed after freeze"):
        check_frozen(root / "manifest.json")


def test_freeze_allows_a_version_bump(tmp_path: Path, fixture_stream: list[dict]) -> None:
    root = _build(tmp_path / "set", fixture_stream)
    freeze_set(root / "manifest.json")
    _build(root, fixture_stream, clean_per_match=6, set_version="0.2.0")
    note = check_frozen(root / "manifest.json")
    assert note is not None
    assert "0.1.0" in note and "0.2.0" in note


def test_freeze_rejects_a_record_from_another_set(
    tmp_path: Path, fixture_stream: list[dict]
) -> None:
    first = _build(tmp_path / "first", fixture_stream, set_id="evalset_first")
    second = _build(tmp_path / "second", fixture_stream, set_id="evalset_second")
    freeze_set(first / "manifest.json", second / FREEZE_FILE)
    with pytest.raises(FrozenSetChanged, match="freeze record is for"):
        check_frozen(second / "manifest.json")


def test_test_split_run_honours_the_freeze(tmp_path: Path, fixture_stream: list[dict]) -> None:
    root = _build(tmp_path / "set", fixture_stream)
    freeze_set(root / "manifest.json")
    run = run_harness(
        root / "manifest.json",
        ExactVerifier(version="1.2.3"),
        split="test",
        verifier_version="1.2.3",
    )
    assert run.freeze_note is None

    _build(root, fixture_stream, clean_per_match=6)
    with pytest.raises(FrozenSetChanged):
        run_harness(
            root / "manifest.json",
            ExactVerifier(version="1.2.3"),
            split="test",
            verifier_version="1.2.3",
        )


def test_dev_split_is_not_frozen(tmp_path: Path, fixture_stream: list[dict]) -> None:
    root = _build(tmp_path / "set", fixture_stream)
    freeze_set(root / "manifest.json")
    _build(root, fixture_stream, clean_per_match=6)
    run = run_harness(root / "manifest.json", ExactVerifier(), split="dev")
    assert run.freeze_note is None
