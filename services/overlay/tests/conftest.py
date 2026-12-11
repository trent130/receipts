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


STAGE_TIMINGS = {"interpret": 1, "explain": 2, "verify": 3, "render": 4}


@pytest.fixture
def compile_docs(fixture_docs):
    from overlay.compile import FixedClock, compile_overlays

    def run(**overrides):
        kwargs = {
            "events": fixture_docs["events"],
            "claims": fixture_docs["claims"],
            "verdicts": fixture_docs["verdicts"],
            "snapshots": fixture_docs["snapshots"],
            "profiles": fixture_docs["profiles"],
            "clock": FixedClock("2026-10-14T11:00:00.000Z"),
            "stage_timings": dict(STAGE_TIMINGS),
        }
        kwargs.update(overrides)
        return compile_overlays(**kwargs)

    return run
