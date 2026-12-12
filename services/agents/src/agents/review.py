"""Human review of translated renderings, append-only.

The review tool lists non-English renderings that no human has reviewed yet and
records an approval as a new claim revision that changes *only* ``human_reviewed``
on *one* rendering. Who reviewed it is kept in an append-only review ledger,
because the rendering schema has no reviewer field.

``MemoryStore`` only accepts revisions that append renderings, so a review
revision is written to the append-only claims log this tool owns; see
``.agent/QUESTIONS.md`` for the cross-lane request to add a review rule to the
shared store.
"""

from __future__ import annotations

import argparse
import copy
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import validate as contracts

from receipts_common import jsonio
from receipts_common.io import ContractViolation


class ReviewError(ValueError):
    """The requested review is not allowed."""


@dataclass(frozen=True, slots=True)
class ReviewEntry:
    claim_id: str
    lang: str
    reviewer: str
    revision: int
    reviewed_at: str

    def to_dict(self) -> dict:
        return {
            "claim_id": self.claim_id,
            "lang": self.lang,
            "reviewer": self.reviewer,
            "revision": self.revision,
            "reviewed_at": self.reviewed_at,
        }


def latest_claims(claims: list[dict]) -> list[dict]:
    """Latest revision per claim id, in first-seen order."""
    latest: dict[str, dict] = {}
    for claim in claims:
        latest[claim["claim_id"]] = claim
    return list(latest.values())


def unreviewed_renderings(claims: list[dict]) -> list[dict]:
    rows = []
    for claim in latest_claims(claims):
        for rendering in claim["renderings"]:
            if rendering["lang"] != "en" and not rendering["human_reviewed"]:
                rows.append(
                    {
                        "claim_id": claim["claim_id"],
                        "match_id": claim["match_id"],
                        "lang": rendering["lang"],
                        "origin": rendering["origin"],
                        "text": rendering["text"],
                    }
                )
    return rows


def approve(
    claim: dict, lang: str, reviewer: str, *, reviewed_at: str | None = None
) -> tuple[dict, ReviewEntry]:
    """Return a revision that sets ``human_reviewed`` on one rendering plus its ledger entry."""
    if not reviewer or not reviewer.strip():
        raise ReviewError("reviewer must be non-empty")
    errors = contracts.validate_claim(claim)
    if errors:
        raise ContractViolation("claims", errors)
    targets = [r for r in claim["renderings"] if r["lang"] == lang]
    if not targets:
        raise ReviewError(f"claim {claim['claim_id']} has no {lang} rendering")
    if lang == "en":
        raise ReviewError("English renderings are authored, not reviewed translations")
    if len(targets) > 1:
        raise ReviewError(f"claim {claim['claim_id']} has duplicate {lang} renderings")
    if targets[0]["human_reviewed"]:
        raise ReviewError(f"the {lang} rendering of {claim['claim_id']} is already reviewed")

    revised = copy.deepcopy(claim)
    for rendering in revised["renderings"]:
        if rendering["lang"] == lang:
            rendering["human_reviewed"] = True
    errors = contracts.validate_claim(revised)
    if errors:
        raise ContractViolation("claims", errors)
    _assert_review_only_change(claim, revised)
    entry = ReviewEntry(
        claim_id=claim["claim_id"],
        lang=lang,
        reviewer=reviewer.strip(),
        revision=1,
        reviewed_at=reviewed_at or datetime.now(UTC).isoformat(timespec="milliseconds"),
    )
    return revised, entry


def _assert_review_only_change(previous: dict, current: dict) -> None:
    old = copy.deepcopy(previous)
    new = copy.deepcopy(current)
    old.pop("renderings")
    new.pop("renderings")
    if old != new:
        raise ReviewError("a review revision may change renderings only")
    if len(previous["renderings"]) != len(current["renderings"]):
        raise ReviewError("a review revision may not add or remove renderings")
    changed = 0
    for before, after in zip(previous["renderings"], current["renderings"], strict=True):
        if before == after:
            continue
        if {
            key: value for key, value in before.items() if key != "human_reviewed"
        } != {key: value for key, value in after.items() if key != "human_reviewed"}:
            raise ReviewError("a review revision may change human_reviewed only")
        if before["human_reviewed"] or not after["human_reviewed"]:
            raise ReviewError("a review revision may only set human_reviewed to true")
        changed += 1
    if changed != 1:
        raise ReviewError("a review revision must flip exactly one rendering")


def read_claims(path: str | Path) -> list[dict]:
    path = Path(path)
    if not path.exists():
        return []
    claims = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        claim = jsonio.loads(line)
        errors = contracts.validate_claim(claim)
        if errors:
            raise ContractViolation("claims", [f"line {line_number}: {error}" for error in errors])
        claims.append(claim)
    return claims


def read_ledger(path: str | Path) -> list[dict]:
    path = Path(path)
    if not path.exists():
        return []
    return [
        jsonio.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def record_review(
    claims_path: str | Path,
    ledger_path: str | Path,
    claim_id: str,
    lang: str,
    reviewer: str,
) -> ReviewEntry:
    """Append the reviewed claim revision and the reviewer entry; never rewrite history."""
    claims = read_claims(claims_path)
    previous = next((c for c in reversed(claims) if c["claim_id"] == claim_id), None)
    if previous is None:
        raise ReviewError(f"unknown claim {claim_id}")
    revision = sum(1 for c in claims if c["claim_id"] == claim_id) + 1
    revised, entry = approve(previous, lang, reviewer)
    entry = ReviewEntry(
        claim_id=entry.claim_id,
        lang=entry.lang,
        reviewer=entry.reviewer,
        revision=revision,
        reviewed_at=entry.reviewed_at,
    )
    with Path(claims_path).open("a", encoding="utf-8") as claims_file:
        claims_file.write(
            json.dumps(revised, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"
        )
    with Path(ledger_path).open("a", encoding="utf-8") as ledger_file:
        ledger_file.write(
            json.dumps(entry.to_dict(), sort_keys=True, ensure_ascii=False, allow_nan=False)
            + "\n"
        )
    return entry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m agents.review",
        description="List unreviewed translated renderings or record a human review.",
    )
    parser.add_argument("--claims", required=True, help="append-only claims JSONL log")
    parser.add_argument("--ledger", default="out/reviews.jsonl", help="review ledger JSONL")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="list unreviewed renderings")
    approve_parser = commands.add_parser("approve", help="record a review")
    approve_parser.add_argument("--claim", required=True)
    approve_parser.add_argument("--lang", required=True)
    approve_parser.add_argument("--reviewer", required=True)
    args = parser.parse_args(argv)
    if args.command == "list":
        for row in unreviewed_renderings(read_claims(args.claims)):
            print(
                f"{row['claim_id']} {row['lang']} ({row['origin']}): {row['text']}",
                flush=True,
            )
        return 0
    entry = record_review(args.claims, args.ledger, args.claim, args.lang, args.reviewer)
    print(
        f"reviewed {entry.claim_id} {entry.lang} by {entry.reviewer} "
        f"(revision {entry.revision})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
