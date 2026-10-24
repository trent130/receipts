"""Fixture paths and small document builders shared by the stats lane tests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
VALID = ROOT / "contracts" / "examples" / "valid"
MATCH_ID = "ngt-ald-demo01"


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def load_events() -> list[dict]:
    return load_jsonl(VALID / "match_stream.jsonl")


def team(entity_id: str) -> dict[str, str]:
    return {"entity_type": "team", "entity_id": entity_id}


def player(entity_id: str) -> dict[str, str]:
    return {"entity_type": "player", "entity_id": entity_id}


def match(entity_id: str = MATCH_ID) -> dict[str, str]:
    return {"entity_type": "match", "entity_id": entity_id}
