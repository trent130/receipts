"""The event-stream ingest boundary rejects non-finite JSON numbers."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from stats.stream import StreamValidationError, load_events

ROOT = Path(__file__).resolve().parents[3]
EXAMPLE_STREAM = ROOT / "contracts" / "examples" / "valid" / "match_stream.jsonl"


def _first_event() -> dict:
    return json.loads(EXAMPLE_STREAM.read_text(encoding="utf-8").splitlines()[0])


def test_ordinary_stream_still_loads():
    events = load_events(EXAMPLE_STREAM)
    assert events[0]["type"] == "match_metadata"


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_non_finite_event_is_rejected_at_ingest(tmp_path, constant):
    event = _first_event()
    line = json.dumps(event)[:-1] + f', "extra": {constant}}}'
    path = tmp_path / "events.jsonl"
    path.write_text(line + "\n", encoding="utf-8")
    with pytest.raises(StreamValidationError, match="not JSON.*non-finite"):
        load_events(path)
