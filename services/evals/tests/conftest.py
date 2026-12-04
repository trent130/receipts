from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def contract_root() -> Path:
    return ROOT / "contracts"


@pytest.fixture
def fixture_stream(contract_root: Path) -> list[dict]:
    path = contract_root / "examples" / "valid" / "match_stream.jsonl"
    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


@pytest.fixture
def fixture_claims(contract_root: Path) -> list[dict]:
    path = contract_root / "examples" / "valid" / "claims.json"
    return json.loads(path.read_text(encoding="utf-8"))
