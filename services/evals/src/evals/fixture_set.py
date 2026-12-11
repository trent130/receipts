"""Deterministic fixture-derived clean claims and streams for local acceptance."""

from __future__ import annotations

import copy
import hashlib
from collections.abc import Iterable


def clone_stream(events: list[dict], match_id: str) -> list[dict]:
    cloned = copy.deepcopy(events)
    for event in cloned:
        event["match_id"] = match_id
    cloned[0]["payload"]["generator"]["name"] = "receipts-eval-fixture"
    return cloned


def bootstrap_fixture_sources(
    streams: dict[str, list[dict]],
    *,
    clean_per_match: dict[str, int] | None = None,
) -> dict[str, list[dict]]:
    """Build clean claim lists for each supplied match, with unique IDs per match."""
    sources: dict[str, list[dict]] = {}
    for match_id, events in streams.items():
        count = (clean_per_match or {}).get(match_id, 5)
        sources[match_id] = _synthetic_claims(events, match_id, count)
    return sources


def _fixture_claims() -> list[dict]:
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[4]
    path = root / "contracts" / "examples" / "valid" / "claims.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _synthetic_claims(events: list[dict], match_id: str, count: int) -> list[dict]:
    base = _fixture_claims()
    first_number = _claim_number(match_id)
    if first_number + count > 9_999_999:
        raise ValueError(f"claim id space exhausted for {match_id}")
    claims: list[dict] = []
    for index in range(count):
        claim = copy.deepcopy(base[index % len(base)])
        claim["match_id"] = match_id
        claim["claim_id"] = f"cl_{first_number + index:07d}"
        claim.pop("supersedes", None)
        if claim["assertion"]["kind"] == "causal_explanation":
            if len(claims) < 2:
                continue
            dependencies = claims[-2:]
            remapped = [item["claim_id"] for item in dependencies]
            claim["depends_on"] = remapped
            claim["assertion"]["cause_claim_id"] = remapped[0]
            claim["assertion"]["effect_claim_id"] = remapped[1]
            claim["as_of_seq"] = max(
                claim["as_of_seq"],
                dependencies[0]["as_of_seq"],
                dependencies[1]["as_of_seq"],
            )
        claims.append(claim)
    return claims


def _claim_number(match_id: str) -> int:
    """Stable 7-digit claim-id base. Python's str hash is salted, sha256 is not."""
    digest = hashlib.sha256(match_id.encode("utf-8")).digest()
    bucket = int.from_bytes(digest[:4], "big") % 400_000
    return 1_000_000 + bucket * 20


def unique_claims(groups: Iterable[Iterable[dict]]) -> list[dict]:
    result: list[dict] = []
    seen: set[str] = set()
    for group in groups:
        for claim in group:
            if claim["claim_id"] not in seen:
                result.append(claim)
                seen.add(claim["claim_id"])
    return result
