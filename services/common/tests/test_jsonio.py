"""The shared strict JSON reader rejects non-finite numbers at the boundary."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from receipts_common import jsonio


def test_ordinary_json_still_loads():
    assert jsonio.loads('{"a": [1, 2.5, true, null, "x"]}') == {
        "a": [1, 2.5, True, None, "x"]
    }


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_non_finite_constants_are_rejected(constant):
    with pytest.raises(ValueError, match="non-finite JSON number"):
        jsonio.loads(f'{{"value": {constant}}}')


def test_the_standard_library_would_accept_them():
    # Why the helper exists: json.loads accepts these tokens by default.
    assert json.loads('{"value": NaN}')["value"] != json.loads('{"value": NaN}')["value"]


def test_load_file_reads_and_rejects(tmp_path):
    good = tmp_path / "good.json"
    good.write_text('{"seed": 7}', encoding="utf-8")
    assert jsonio.load_file(good) == {"seed": 7}
    bad = tmp_path / "bad.json"
    bad.write_text('{"seed": Infinity}', encoding="utf-8")
    with pytest.raises(ValueError, match="non-finite JSON number"):
        jsonio.load_file(bad)


def test_every_ingest_point_uses_the_strict_reader():
    """Guard: a new bare json.load(s) outside jsonio would bypass FC-2 silently.

    contracts/ is deliberately not scanned: it is frozen and its plain json.loads
    is the FC-2 issue itself (see docs/contract-issues.md).
    """
    root = Path(__file__).resolve().parents[3]
    offenders: list[str] = []
    for base in (root / "services", root / "scripts"):
        for path in base.rglob("*.py"):
            if "tests" in path.parts or path.name == "jsonio.py":
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr in {"load", "loads"}
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "json"
                ):
                    offenders.append(f"{path.relative_to(root)}:{node.lineno}")
    assert offenders == []
