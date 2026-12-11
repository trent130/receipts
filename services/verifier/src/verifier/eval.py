"""Small eval-set runner used by the Verifier lane."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import validate as contracts

from receipts_common.llm import LLMClient

from .service import Verifier


def evaluate_manifest(
    path: str | Path,
    *,
    snapshots: list[dict] | None = None,
    llm_factory: Callable[[], LLMClient] | None = None,
) -> dict:
    path = Path(path)
    manifest = json.loads(path.read_text(encoding="utf-8"))
    labels = [
        json.loads(line)
        for line in (path.parent / manifest["labels_file"]).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    stream_path = path.parent / manifest["streams"][0]["file"]
    events = [
        json.loads(line)
        for line in stream_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    counts = {"verified": 0, "rejected": 0, "pending": 0, "mismatched": 0}
    deterministic_fail = 0
    deterministic_total = 0
    deterministic_codes = set(contracts.CORRUPTION_OPERATORS.values()) - {
        "rendering_adds_detail",
        "rendering_contradicts",
        "translation_drift",
    }
    clean_fail = 0
    clean_total = 0
    claims = [label["claim"] for label in labels]
    for label in labels:
        verifier = Verifier(
            events=events,
            claims=claims,
            snapshots=snapshots,
            llm=llm_factory() if llm_factory else None,
        )
        verdict = verifier.check(label["claim"])
        if verdict is None:
            counts["pending"] += 1
            continue
        counts[verdict["status"]] += 1
        expected = label["expected"]["status"]
        if verdict["status"] != expected:
            counts["mismatched"] += 1
        origin = label["origin"]
        expected_codes = set(label["expected"]["failure_codes"])
        if origin == "generated_corrupted" and expected_codes & deterministic_codes:
            deterministic_total += 1
            if verdict["status"] != "rejected":
                deterministic_fail += 1
        if origin in {"generated_clean", "hand_written"} and expected == "verified":
            clean_total += 1
            if verdict["status"] != "verified":
                clean_fail += 1
    return {
        "counts": counts,
        "gates": {
            "deterministic_catch_rate": 1.0
            if deterministic_total == 0
            else 1 - deterministic_fail / deterministic_total,
            "clean_false_reject_rate": 0.0 if clean_total == 0 else clean_fail / clean_total,
        },
    }
