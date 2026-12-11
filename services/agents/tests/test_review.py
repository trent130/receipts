"""Review tool tests (requirement 3.4)."""

from __future__ import annotations

import copy
import json

import pytest
import validate as contracts
from agents.ids import ClaimIdAllocator
from agents.review import (
    ReviewError,
    approve,
    latest_claims,
    main,
    read_claims,
    read_ledger,
    record_review,
    unreviewed_renderings,
)
from agents.rules import RulesAnalyst
from helpers import load_events, load_snapshots


def claim_with_translation() -> dict:
    ids = ClaimIdAllocator()
    claim = RulesAnalyst(ids).claims(load_events(), snapshots=load_snapshots())[0]
    claim = copy.deepcopy(claim)
    claim["renderings"] = [r for r in claim["renderings"] if r["lang"] == "en"]
    claim["renderings"].append(
        {
            "lang": "sw",
            "text": "Sami Haddad afunga kwa Northgate FC; shuti hiyo ilikuwa na xG ya 0.31.",
            "origin": "translated",
            "human_reviewed": False,
        }
    )
    return claim


def test_unreviewed_renderings_lists_only_non_english_unreviewed_text():
    claim = claim_with_translation()

    rows = unreviewed_renderings([claim])

    assert rows == [
        {
            "claim_id": claim["claim_id"],
            "match_id": claim["match_id"],
            "lang": "sw",
            "origin": "translated",
            "text": claim["renderings"][1]["text"],
        }
    ]


def test_approve_flips_one_rendering_and_records_the_reviewer():
    claim = claim_with_translation()

    revised, entry = approve(claim, "sw", "reviewer-1", reviewed_at="2026-12-11T10:00:00.000Z")

    assert contracts.validate_claim(revised) == []
    assert revised["renderings"][0] == claim["renderings"][0]
    assert revised["renderings"][1]["human_reviewed"] is True
    assert revised["renderings"][1]["text"] == claim["renderings"][1]["text"]
    assert entry.reviewer == "reviewer-1"
    assert entry.lang == "sw"
    assert entry.claim_id == claim["claim_id"]
    assert unreviewed_renderings([revised]) == []


def test_approve_refuses_english_reviewed_claims_and_unknown_languages():
    claim = claim_with_translation()

    with pytest.raises(ReviewError, match="no fr rendering"):
        approve(claim, "fr", "reviewer-1")
    with pytest.raises(ReviewError, match="not reviewed translations"):
        approve(claim, "en", "reviewer-1")
    with pytest.raises(ReviewError, match="non-empty"):
        approve(claim, "sw", "  ")

    reviewed = copy.deepcopy(claim)
    reviewed["renderings"][1]["human_reviewed"] = True
    with pytest.raises(ReviewError, match="already reviewed"):
        approve(reviewed, "sw", "reviewer-1")


def test_review_revision_cannot_touch_anything_but_human_reviewed():
    claim = claim_with_translation()
    revised, _ = approve(claim, "sw", "reviewer-1")

    tampered = copy.deepcopy(revised)
    tampered["renderings"][1]["text"] = "changed"
    from agents.review import _assert_review_only_change

    with pytest.raises(ReviewError, match="human_reviewed only"):
        _assert_review_only_change(claim, tampered)

    tampered = copy.deepcopy(revised)
    tampered["salience"] = 0.1
    with pytest.raises(ReviewError, match="renderings only"):
        _assert_review_only_change(claim, tampered)


def test_review_cli_appends_revision_and_ledger(tmp_path, capsys):
    claim = claim_with_translation()
    claims_path = tmp_path / "claims.jsonl"
    ledger_path = tmp_path / "reviews.jsonl"
    claims_path.write_text(json.dumps(claim) + "\n", encoding="utf-8")

    assert main(["--claims", str(claims_path), "list"]) == 0
    assert "sw (translated)" in capsys.readouterr().out

    assert (
        main(
            [
                "--claims",
                str(claims_path),
                "--ledger",
                str(ledger_path),
                "approve",
                "--claim",
                claim["claim_id"],
                "--lang",
                "sw",
                "--reviewer",
                "reviewer-1",
            ]
        )
        == 0
    )

    claims = read_claims(claims_path)
    assert len(claims) == 2
    assert claims[-1]["renderings"][1]["human_reviewed"] is True
    ledger = read_ledger(ledger_path)
    assert ledger[-1]["reviewer"] == "reviewer-1"
    assert ledger[-1]["revision"] == 2
    assert latest_claims(claims)[0]["renderings"][1]["human_reviewed"] is True

    capsys.readouterr()
    assert main(["--claims", str(claims_path), "list"]) == 0
    assert capsys.readouterr().out == ""


def test_record_review_rejects_unknown_claim(tmp_path):
    claims_path = tmp_path / "claims.jsonl"
    claims_path.write_text(json.dumps(claim_with_translation()) + "\n", encoding="utf-8")

    with pytest.raises(ReviewError, match="unknown claim"):
        record_review(claims_path, tmp_path / "reviews.jsonl", "cl_9999999", "sw", "r1")
