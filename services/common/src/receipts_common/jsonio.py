"""Strict JSON reading at document boundaries.

Python's ``json`` module accepts ``NaN``, ``Infinity`` and ``-Infinity`` by
default, although none of them is JSON (RFC 8259). The frozen schema validators
cannot reject them either: ``jsonschema`` treats NaN as a number and every
comparison with NaN is false. Every document this project ingests is real JSON,
so the shared reader rejects those constants at the boundary and fails closed
instead of letting a non-finite number reach a validator or a store.

Writers keep the matching guarantee with ``json.dumps(..., allow_nan=False)``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _reject_constant(name: str) -> Any:
    raise ValueError(f"non-finite JSON number {name!r} is not allowed")


def loads(text: str | bytes | bytearray, **kwargs: Any) -> Any:
    """``json.loads`` that raises ``ValueError`` for NaN/Infinity/-Infinity."""
    kwargs["parse_constant"] = _reject_constant
    return json.loads(text, **kwargs)


def load_file(path: str | Path, **kwargs: Any) -> Any:
    """Read a UTF-8 JSON file and parse it with :func:`loads`."""
    return loads(Path(path).read_text(encoding="utf-8"), **kwargs)
