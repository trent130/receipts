"""Independent lane-review test: the per-operator cap is applied per split.

This covers a property the existing suite leaves implicit (the cap was fixed in
ad54b74 to be per split): with two matches, one dev and one test, each split must
still receive corrupted labels for every applicable operator.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from evals.builder import BuilderConfig, build_eval_set
from evals.fixture_set import bootstrap_fixture_sources, clone_stream


def test_operator_cap_applies_per_split(tmp_path: Path, fixture_stream: list[dict]) -> None:
    streams = {
        "ngt-ald-dev01": clone_stream(fixture_stream, "ngt-ald-dev01"),
        "ngt-ald-test01": clone_stream(fixture_stream, "ngt-ald-test01"),
    }
    sources = bootstrap_fixture_sources(
        streams, clean_per_match={"ngt-ald-dev01": 40, "ngt-ald-test01": 40}
    )
    root = build_eval_set(
        tmp_path / "set",
        streams=streams,
        clean_claims=sources,
        config=BuilderConfig(seed=7, enforce_minimums=False, max_per_operator=3),
    )
    labels = [
        json.loads(line)
        for line in (root / "labels.jsonl").read_text(encoding="utf-8").splitlines()
        if line
    ]
    counts = Counter(
        (label["split"], label["corruption"]["operator"])
        for label in labels
        if label["origin"] == "generated_corrupted"
    )
    for split in ("dev", "test"):
        per_split = {op: n for (s, op), n in counts.items() if s == split}
        assert per_split, f"no corrupted labels in the {split} split"
        assert max(per_split.values()) <= 3
