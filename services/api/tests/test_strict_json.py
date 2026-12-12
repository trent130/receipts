"""Fixture documents are read through the strict JSON reader."""

from __future__ import annotations

import pytest

from api.fixtures import read_json, read_jsonl


def test_ordinary_documents_still_load(tmp_path):
    path = tmp_path / "claims.json"
    path.write_text('[{"claim_id": "cl_0000001"}]', encoding="utf-8")
    assert read_json(path) == [{"claim_id": "cl_0000001"}]
    lines = tmp_path / "claims.jsonl"
    lines.write_text('{"claim_id": "cl_0000001"}\n', encoding="utf-8")
    assert read_jsonl(lines) == [{"claim_id": "cl_0000001"}]


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_json_document_with_a_non_finite_number_is_rejected(tmp_path, constant):
    path = tmp_path / "snapshot.json"
    path.write_text(f'{{"metrics": {{"possession_pct": {constant}}}}}', encoding="utf-8")
    with pytest.raises(ValueError, match="non-finite JSON number"):
        read_json(path)


def test_jsonl_line_with_nan_is_rejected(tmp_path):
    path = tmp_path / "events.jsonl"
    path.write_text('{"seq": 1, "xg": NaN}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="non-finite JSON number"):
        read_jsonl(path)
