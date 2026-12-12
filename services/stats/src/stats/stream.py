"""Validated event loading for the stats engine.

Every event that enters the engine passes the frozen event contract first. The schema
expansion is adapted from the generator's fast path: the contracts are draft 2020-12 with
URN references, which the small draft-07 compiler used here cannot resolve, so the event
variant is inlined from ``validate.REGISTRY`` before compiling. Semantic stream rules come
from ``validate.check_event_stream`` so the engine and the validator cannot disagree.
"""

from __future__ import annotations

import math
from functools import cache
from pathlib import Path
from typing import Any

import fastjsonschema
import validate as contracts

from receipts_common import jsonio


class StreamValidationError(ValueError):
    """An event stream that violates the frozen event contract."""


_EVENT_TYPES = frozenset(contracts.EVENT_TYPE_TO_DEF)
_SCHEMA_REF = "urn:receipts:schema:v1:event#/$defs/"


def _expand_contract_schema(schema: Any, source: dict[str, Any]) -> Any:
    if isinstance(schema, list):
        return [_expand_contract_schema(item, source) for item in schema]
    if not isinstance(schema, dict):
        return schema
    if "$ref" in schema:
        reference = schema["$ref"]
        uri, _, pointer = reference.partition("#")
        target_doc = source if not uri else contracts.REGISTRY.contents(uri)
        target: Any = target_doc
        if pointer:
            for part in pointer.lstrip("/").split("/"):
                target = target[part.replace("~1", "/").replace("~0", "~")]
        expanded = _expand_contract_schema(target, target_doc)
        siblings = {key: value for key, value in schema.items() if key != "$ref"}
        if not siblings:
            return expanded
        return {"allOf": [expanded, _expand_contract_schema(siblings, source)]}
    return {key: _expand_contract_schema(value, source) for key, value in schema.items()}


def _flatten_all_of(schema: Any) -> Any:
    if isinstance(schema, list):
        return [_flatten_all_of(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    schema = {key: _flatten_all_of(value) for key, value in schema.items()}
    parts = schema.pop("allOf", [])
    if not parts:
        return schema
    merged: dict[str, Any] = {}
    for part in (*parts, schema):
        if not isinstance(part, dict):
            return {"allOf": [*parts, schema]}
        for key, value in part.items():
            if key == "properties":
                merged.setdefault(key, {}).update(value)
            elif key == "required":
                merged[key] = list(dict.fromkeys([*merged.get(key, []), *value]))
            elif key == "unevaluatedProperties" and value is False:
                merged["additionalProperties"] = False
            else:
                merged[key] = value
    return merged


@cache
def _event_validator(event_type: str) -> Any:
    definition = contracts.EVENT_TYPE_TO_DEF[event_type]
    source = contracts.REGISTRY.contents("urn:receipts:schema:v1:event")
    schema: Any = source
    for part in f"$defs/{definition}".split("/"):
        schema = schema[part]
    expanded = _flatten_all_of(_expand_contract_schema(schema, source))
    expanded["$schema"] = "http://json-schema.org/draft-07/schema#"
    return fastjsonschema.compile(expanded, use_default=False)


def ensure_finite(value: Any, where: str) -> None:
    """Reject NaN and infinities: they are not JSON numbers, even when jsonschema accepts them."""
    if isinstance(value, float):
        if not math.isfinite(value):
            raise StreamValidationError(f"{where}: non-finite number {value!r}")
    elif isinstance(value, dict):
        for key, item in value.items():
            ensure_finite(item, f"{where}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            ensure_finite(item, f"{where}[{index}]")


def validate_event_document(event: dict[str, Any]) -> None:
    """Validate one event against its variant of the frozen event schema."""
    if not isinstance(event, dict):
        raise StreamValidationError("event must be an object")
    event_type = event.get("type")
    if event_type not in _EVENT_TYPES:
        raise StreamValidationError(f"event seq {event.get('seq')!r}: unknown type {event_type!r}")
    try:
        _event_validator(event_type)(event)
    except fastjsonschema.JsonSchemaException as exc:
        raise StreamValidationError(
            f"invalid event seq {event.get('seq')!r} ({event_type}): {exc.message}"
        ) from exc


def validate_stream(events: list[dict[str, Any]]) -> None:
    """Validate an entire stream: envelope order plus the frozen contract's semantics."""
    if not isinstance(events, list) or not events:
        raise StreamValidationError("event stream is empty")
    if events[0].get("type") != "match_metadata":
        raise StreamValidationError("event stream must start with match_metadata")
    match_id = events[0].get("match_id")
    previous_time = -1
    for index, event in enumerate(events, start=1):
        if not isinstance(event, dict):
            raise StreamValidationError(f"event at position {index} is not an object")
        if event.get("seq") != index:
            raise StreamValidationError(
                f"event seq {event.get('seq')!r}: expected seq {index} (gapless, starting at 1)"
            )
        if event.get("match_id") != match_id:
            raise StreamValidationError(
                f"event seq {index}: match_id {event.get('match_id')!r} differs from the stream"
            )
        start = event.get("match_time_ms")
        if not isinstance(start, int) or isinstance(start, bool) or start < previous_time:
            raise StreamValidationError(
                f"event seq {index}: match_time_ms goes backwards or is not an integer"
            )
        previous_time = start
    for index, event in enumerate(events, start=1):
        validate_event_document(event)
        ensure_finite(event, f"event seq {index}")
    errors = contracts.check_event_stream(events)
    if errors:
        raise StreamValidationError("invalid event stream: " + "; ".join(errors[:8]))


def load_events(path: str | Path, *, validate: bool = True) -> list[dict[str, Any]]:
    """Load a JSONL stream, validating every event unless the caller already did."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise StreamValidationError(f"cannot read event stream {path}: {exc}") from exc
    events: list[dict[str, Any]] = []
    # JSONL is newline-delimited: split on "\n" only, never on U+2028/U+2029/U+0085,
    # which may legally appear inside JSON strings.
    for number, line in enumerate(text.split("\n"), start=1):
        if line.endswith("\r"):
            line = line[:-1]
        if not line.strip():
            continue
        try:
            event = jsonio.loads(line)
        except ValueError as exc:
            raise StreamValidationError(f"event stream line {number} is not JSON: {exc}") from exc
        if not isinstance(event, dict):
            raise StreamValidationError(f"event stream line {number} is not an object")
        events.append(event)
    if validate:
        validate_stream(events)
    return events
