"""Small eval-set runner used by the Verifier lane."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import validate as contracts

from receipts_common.ids import IdAllocator
from receipts_common.llm import LLMClient

from .service import Verifier

JUDGE_CODES = {"rendering_adds_detail", "rendering_contradicts", "translation_drift"}
DETERMINISTIC_CODES = set(contracts.CORRUPTION_OPERATORS.values()) - JUDGE_CODES


def evaluate_manifest(
    path: str | Path,
    *,
    snapshots: list[dict] | None = None,
    llm_factory: Callable[[], LLMClient] | None = None,
) -> dict:
    manifest, labels, streams, errors = contracts.load_eval_set(path)
    for label in labels:
        errors.extend(
            f"label {label.get('label_id')}: {message}"
            for message in contracts.validate_eval_label(label)
        )
        match_id = label.get("claim", {}).get("match_id")
        if match_id is not None and match_id not in streams:
            errors.append(f"label {label.get('label_id')}: match {match_id} is not in the manifest")
    if manifest["label_count"] != len(labels):
        errors.append(
            f"manifest: label_count {manifest['label_count']} but {len(labels)} labels"
        )
    for stream in manifest["streams"]:
        count = len(streams.get(stream["match_id"], []))
        if count != stream["event_count"]:
            errors.append(
                f"manifest: stream {stream['match_id']} has {count} events, "
                f"manifest says {stream['event_count']}"
            )
    if errors:
        raise ValueError("invalid eval set: " + "; ".join(errors))
    counts = {"verified": 0, "rejected": 0, "pending": 0, "mismatched": 0}
    judge_class = {"caught": 0, "total": 0}
    deterministic_fail = 0
    deterministic_total = 0
    clean_fail = 0
    clean_total = 0
    # One canonical claim per id: corrupted labels reuse a clean claim's id, and a
    # causal label's dependencies must resolve to the clean originals.
    canonical: dict[str, dict] = {}
    for label in labels:
        if label["origin"] != "generated_corrupted":
            canonical[label["claim"]["claim_id"]] = label["claim"]
    ids = IdAllocator()
    verdicts: list[dict] = []
    for label in labels:
        match_id = label["claim"]["match_id"]
        scoped = dict(canonical)
        scoped[label["claim"]["claim_id"]] = label["claim"]
        verifier = Verifier(
            events=streams[match_id],
            claims=list(scoped.values()),
            snapshots=[
                snapshot for snapshot in snapshots or [] if snapshot.get("match_id") == match_id
            ],
            llm=llm_factory() if llm_factory else None,
            ids=ids,
        )
        verdict = verifier.check(label["claim"])
        if verdict is None:
            counts["pending"] += 1
            continue
        verdicts.append(verdict)
        counts[verdict["status"]] += 1
        expected = label["expected"]["status"]
        if verdict["status"] != expected:
            counts["mismatched"] += 1
        origin = label["origin"]
        expected_codes = set(label["expected"]["failure_codes"])
        if origin == "generated_corrupted" and expected_codes & DETERMINISTIC_CODES:
            deterministic_total += 1
            if verdict["status"] != "rejected":
                deterministic_fail += 1
        if origin == "generated_corrupted" and expected_codes & JUDGE_CODES:
            judge_class["total"] += 1
            if verdict["status"] == "rejected":
                judge_class["caught"] += 1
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
        "judge_class": judge_class,
        "verdicts": verdicts,
    }
