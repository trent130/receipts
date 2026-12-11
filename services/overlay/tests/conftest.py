from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
EXAMPLES = ROOT / "contracts" / "examples" / "valid"


def _read_json(name: str):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def _read_jsonl(name: str):
    return [
        json.loads(line)
        for line in (EXAMPLES / name).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


@pytest.fixture
def fixture_docs():
    return {
        "events": _read_jsonl("match_stream.jsonl"),
        "claims": _read_json("claims.json"),
        "verdicts": _read_json("verdicts.json"),
        "snapshots": _read_json("snapshots.json"),
        "profiles": _read_json("profiles.json"),
        "overlays": _read_jsonl("overlays.jsonl"),
    }
