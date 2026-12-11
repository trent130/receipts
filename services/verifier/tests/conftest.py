from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
CONTRACTS = ROOT / "contracts"


@pytest.fixture(scope="session")
def valid_dir() -> Path:
    return CONTRACTS / "examples" / "valid"


@pytest.fixture(scope="session")
def eval_manifest() -> Path:
    return CONTRACTS / "examples" / "eval" / "manifest.json"


@pytest.fixture(scope="session")
def events(valid_dir: Path) -> list[dict]:
    return _load_jsonl(valid_dir / "match_stream.jsonl")


@pytest.fixture(scope="session")
def claims(valid_dir: Path) -> list[dict]:
    return json.loads((valid_dir / "claims.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def snapshots(valid_dir: Path) -> list[dict]:
    return json.loads((valid_dir / "snapshots.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def demo_events() -> list[dict]:
    """The committed 20-minute demo cut, the stream the demo claims are built on."""
    return _load_jsonl(ROOT / "tests" / "golden" / "demo-20min.jsonl")


@pytest.fixture(scope="session")
def labels() -> list[dict]:
    return _load_jsonl(CONTRACTS / "examples" / "eval" / "labels.jsonl")


def _load_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
