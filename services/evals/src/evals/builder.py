"""Build deterministic, contract-valid clean/corrupted eval sets."""

from __future__ import annotations

import copy
import hashlib
import json
import random
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import validate as contracts

from receipts_common import jsonio

from .mutator.context import EvalContext
from .mutator.operators import OPERATORS, Skip, apply_operator


@dataclass(frozen=True, slots=True)
class BuilderConfig:
    set_id: str = "evalset_receipts"
    set_version: str = "0.1.0"
    seed: int = 7
    difficulty: str = "obvious"
    enforce_minimums: bool = True
    hand_dir: Path | None = None
    max_per_operator: int | None = None


FAILURE_CHECKS: dict[str, tuple[str, ...]] = {
    "swap_player": ("evidence_supports_assertion",),
    "swap_team": ("evidence_supports_assertion",),
    "shift_window": ("evidence_supports_assertion",),
    "perturb_value": ("assertion_numeric_match",),
    "flip_comparison": ("assertion_numeric_match",),
    "flip_trend": ("assertion_numeric_match",),
    "drop_primary_evidence": ("evidence_supports_assertion",),
    "redirect_evidence": ("evidence_supports_assertion",),
    "fabricate_evidence_id": ("evidence_resolves",),
    "cite_future_event": ("evidence_within_as_of",),
    "invent_causal_link": ("causal_plausibility",),
    "reverse_causal_order": ("causal_precedence",),
    "embellish_rendering": ("rendering_entails_assertion",),
    "contradict_rendering": ("rendering_entails_assertion",),
    "drift_translation": ("translation_fidelity",),
}


def load_hand_labels(directory: str | Path) -> list[dict]:
    """Load hand-authored labels from a strict YAML mapping subset.

    Scalars use JSON syntax; mappings use indentation. Tabs, anchors, flow collections spanning
    lines, and arbitrary Python/YAML object construction are intentionally unsupported.
    """
    root = Path(directory)
    if not root.exists():
        return []
    labels: list[dict] = []
    for path in sorted(root.glob("*.yaml")):
        label = parse_yaml_mapping(path.read_text(encoding="utf-8"), str(path))
        label.setdefault("schema_version", "1.0.0")
        errors = contracts.validate_eval_label(label)
        if errors:
            raise ValueError(f"{path}: invalid hand label: {errors[0]}")
        if label["origin"] != "hand_written":
            raise ValueError(f"{path}: hand labels must have origin hand_written")
        labels.append(label)
    return labels


def parse_yaml_mapping(text: str, source: str = "<yaml>") -> dict[str, Any]:
    if "\t" in text:
        raise ValueError(f"{source}: tabs are not allowed in hand YAML")
    rows: list[tuple[int, str]] = []
    for line_number, raw in enumerate(text.splitlines(), start=1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        if indent % 2:
            raise ValueError(f"{source}:{line_number}: indentation must use two-space steps")
        content = raw.strip()
        if content.startswith(("&", "*", "!", "---", "...")):
            raise ValueError(f"{source}:{line_number}: unsupported YAML construct")
        rows.append((indent, content))
    if not rows or rows[0][0] != 0:
        raise ValueError(f"{source}: expected a top-level mapping")

    def parse_block(pos: int, indent: int) -> tuple[dict[str, Any], int]:
        out: dict[str, Any] = {}
        while pos < len(rows):
            row_indent, content = rows[pos]
            if row_indent < indent:
                break
            if row_indent > indent:
                raise ValueError(f"{source}: unexpected indentation near {content!r}")
            if ":" not in content:
                raise ValueError(f"{source}: expected key: value near {content!r}")
            key, raw_value = content.split(":", 1)
            key = key.strip()
            if not key or key in out:
                raise ValueError(f"{source}: empty or duplicate key {key!r}")
            raw_value = raw_value.strip()
            if raw_value:
                out[key] = _parse_scalar(raw_value, source)
                pos += 1
            else:
                pos += 1
                if pos >= len(rows) or rows[pos][0] <= indent:
                    raise ValueError(f"{source}: {key!r} needs a nested mapping")
                if rows[pos][1] == "-" or rows[pos][1].startswith("- "):
                    out[key], pos = parse_list(pos, indent + 2)
                else:
                    out[key], pos = parse_block(pos, indent + 2)
        return out, pos

    def parse_list(pos: int, indent: int) -> tuple[list[Any], int]:
        out: list[Any] = []
        while pos < len(rows):
            row_indent, content = rows[pos]
            if row_indent < indent:
                break
            if row_indent != indent or not (content == "-" or content.startswith("- ")):
                raise ValueError(f"{source}: expected a list item near {content!r}")
            item = content[1:].strip()
            if not item:
                pos += 1
                if pos >= len(rows) or rows[pos][0] <= indent:
                    raise ValueError(f"{source}: empty list item")
                parsed, pos = parse_block(pos, indent + 2)
                out.append(parsed)
                continue
            if item.startswith("{"):
                out.append(_parse_scalar(item, source))
                pos += 1
                continue
            if ":" not in item:
                out.append(_parse_scalar(item, source))
                pos += 1
                continue
            key, raw_value = item.split(":", 1)
            mapping: dict[str, Any] = {}
            key = key.strip()
            mapping[key] = _parse_scalar(raw_value.strip(), source)
            pos += 1
            while pos < len(rows) and rows[pos][0] > indent:
                child_indent, child = rows[pos]
                if child_indent != indent + 2 or ":" not in child:
                    raise ValueError(f"{source}: expected list item mapping near {child!r}")
                child_key, child_value = child.split(":", 1)
                mapping[child_key.strip()] = _parse_scalar(child_value.strip(), source)
                pos += 1
            out.append(mapping)
        return out, pos

    parsed, end = parse_block(0, 0)
    if end != len(rows):
        raise ValueError(f"{source}: trailing content")
    return parsed


def _parse_scalar(raw: str, source: str) -> Any:
    """Parse a conservative scalar without constructing YAML tags or objects."""
    if raw.startswith(("{", "[", '"')):
        try:
            return jsonio.loads(raw)
        except ValueError as exc:
            raise ValueError(f"{source}: malformed JSON scalar {raw!r}") from exc
    if raw in {"null", "true", "false"}:
        return {"null": None, "true": True, "false": False}[raw]
    if re.fullmatch(r"-?\d+", raw):
        return int(raw)
    if re.fullmatch(r"-?\d+\.\d+", raw):
        return float(raw)
    return raw


def build_eval_set(
    output_dir: str | Path,
    *,
    streams: dict[str, list[dict]],
    clean_claims: dict[str, list[dict]],
    config: BuilderConfig | None = None,
) -> Path:
    config = config or BuilderConfig()
    output = Path(output_dir)
    hand_labels = load_hand_labels(config.hand_dir) if config.hand_dir else []
    split_by_match = _assign_splits(clean_claims, streams)
    all_claims = _flatten_claims(clean_claims)
    claim_pool = [claim for group in _flatten_grouped(clean_claims) for claim in group]
    labels: list[dict] = []
    next_label = 1
    clean_labels: dict[str, dict] = {}
    for claim in all_claims:
        split = split_by_match[claim["match_id"]]
        label = _label(
            next_label,
            split,
            "generated_clean",
            config.difficulty,
            claim,
            {"status": "verified", "failure_codes": [], "failed_checks": []},
        )
        labels.append(label)
        clean_labels[label["label_id"]] = label
        next_label += 1

    rng = random.Random(config.seed)
    used_claim_ids = {claim["claim_id"] for claim in all_claims}
    per_operator: Counter[tuple[str, str]] = Counter()
    for base in list(clean_labels.values()):
        split = base["split"]
        if config.max_per_operator and all(
            per_operator[(split, operator)] >= config.max_per_operator for operator in OPERATORS
        ):
            continue
        context = EvalContext(
            streams[base["claim"]["match_id"]],
            siblings=[
                claim for claim in claim_pool if claim["match_id"] == base["claim"]["match_id"]
            ],
        )
        for operator in sorted(OPERATORS):
            if (
                config.max_per_operator
                and per_operator[(split, operator)] >= config.max_per_operator
            ):
                continue
            result = apply_operator(operator, base["claim"], context, rng)
            if isinstance(result, Skip):
                continue
            mutated, detail = result
            if not _corruption_is_observable(
                code=contracts.CORRUPTION_OPERATORS[operator],
                claim=mutated,
                context=context,
                events=streams[base["claim"]["match_id"]],
            ):
                continue
            if mutated["claim_id"] in used_claim_ids:
                suffix = len(used_claim_ids) % 9_000_000 + 1
                mutated["claim_id"] = f"cl_{suffix:07d}"
            used_claim_ids.add(mutated["claim_id"])
            if mutated["claim_id"] == base["claim"]["claim_id"]:
                mutated["claim_id"] = f"cl_{(len(used_claim_ids) + 1):07d}"
                used_claim_ids.add(mutated["claim_id"])
            code = contracts.CORRUPTION_OPERATORS[operator]
            expected = {
                "status": "rejected",
                "failure_codes": [code],
                "failed_checks": list(FAILURE_CHECKS[operator]),
                "rewritable": operator not in {"invent_causal_link"},
            }
            labels.append(
                _label(
                    next_label,
                    base["split"],
                    "generated_corrupted",
                    "subtle" if operator in _SUBTLE else config.difficulty,
                    mutated,
                    expected,
                    {
                        "operator": operator,
                        "base_label_id": base["label_id"],
                        "detail": detail,
                    },
                )
            )
            next_label += 1
            per_operator[(split, operator)] += 1
    labels.extend(copy.deepcopy(hand_labels))
    labels.sort(key=lambda item: int(item["label_id"].removeprefix("lb_")))
    if config.enforce_minimums:
        errors = check_minimum_counts(labels)
        if errors:
            raise ValueError("eval set minimums not met: " + "; ".join(errors[:5]))
    output.mkdir(parents=True, exist_ok=True)
    _write_sources(output, streams)
    labels_path = output / "labels.jsonl"
    labels_path.write_text(
        "".join(
            json.dumps(label, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n"
            for label in labels
        ),
        encoding="utf-8",
    )
    manifest = {
        "schema_version": "1.0.0",
        "set_id": config.set_id,
        "set_version": config.set_version,
        "labels_file": "labels.jsonl",
        "labels_sha256": hashlib.sha256(labels_path.read_bytes()).hexdigest(),
        "label_count": len(labels),
        "streams": [
            {
                "match_id": match_id,
                "file": f"streams/{match_id}.jsonl",
                "sha256": _sha((output / "streams" / f"{match_id}.jsonl").read_bytes()),
                "event_count": len(events),
            }
            for match_id, events in sorted(streams.items())
        ],
    }
    manifest_path = output / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    errors = contracts.validate_eval_set(manifest_path)
    if errors:
        raise ValueError(f"built eval set is invalid: {errors[0]}")
    return output


_SUBTLE = {
    "invent_causal_link",
    "embellish_rendering",
    "contradict_rendering",
    "drift_translation",
}


def _assign_splits(
    clean_claims: dict[str, list[dict]],
    streams: dict[str, list[dict]],
) -> dict[str, str]:
    matches = sorted(set(streams) | set(clean_claims))
    if len(matches) < 2:
        raise ValueError("at least one dev and one test match are required")
    return {
        match_id: ("dev" if index % 2 == 0 else "test") for index, match_id in enumerate(matches)
    }


def _flatten_grouped(
    clean_claims: dict[str, list[dict]],
) -> list[list[dict]]:
    groups: list[list[dict]] = []
    for value in clean_claims.values():
        groups.append(value)
    return groups


def _flatten_claims(
    clean_claims: dict[str, list[dict]],
) -> list[dict]:
    claims = [claim for group in _flatten_grouped(clean_claims) for claim in group]
    seen: set[str] = set()
    for claim in claims:
        if claim["claim_id"] in seen:
            raise ValueError(f"duplicate source claim ID {claim['claim_id']}")
        seen.add(claim["claim_id"])
    return claims


def _label(
    number: int,
    split: str,
    origin: str,
    difficulty: str,
    claim: dict,
    expected: dict,
    corruption: dict | None = None,
) -> dict:
    label = {
        "schema_version": "1.0.0",
        "label_id": f"lb_{number:07d}",
        "split": split,
        "origin": origin,
        "difficulty": difficulty,
        "claim": copy.deepcopy(claim),
        "expected": expected,
    }
    if corruption:
        label["corruption"] = corruption
    errors = contracts.validate_eval_label(label)
    if errors:
        raise ValueError(f"label {label['label_id']} is invalid: {errors[0]}")
    return label


def _write_sources(output: Path, streams: dict[str, list[dict]]) -> None:
    stream_dir = output / "streams"
    stream_dir.mkdir(exist_ok=True)
    for match_id, events in streams.items():
        path = stream_dir / f"{match_id}.jsonl"
        path.write_text(
            "".join(json.dumps(event, sort_keys=True, allow_nan=False) + "\n" for event in events),
            encoding="utf-8",
        )


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_minimum_counts(labels: list[dict]) -> list[str]:
    errors: list[str] = []
    test_clean = sum(
        item["split"] == "test"
        and item["origin"] == "generated_clean"
        and item.get("expected", {}).get("status") == "verified"
        for item in labels
    )
    if test_clean < 150:
        errors.append(f"need 150 clean test labels, found {test_clean}")
    counts = Counter(
        item["corruption"]["operator"]
        for item in labels
        if item["split"] == "test" and item["origin"] == "generated_corrupted"
    )
    for operator in OPERATORS:
        if counts[operator] < 25:
            errors.append(f"need 25 test labels for {operator}, found {counts[operator]}")
    return errors


def _corruption_is_observable(
    *,
    code: str,
    claim: dict,
    context: EvalContext,
    events: list[dict],
) -> bool:
    """Skip a mutation unless the frozen semantic validator detects its claimed code."""
    if code == "causal_order_violation":
        dependencies = [context.sibling(claim_id) for claim_id in claim.get("depends_on", [])]
        if any(item is None for item in dependencies):
            return False
        errors = contracts.check_claims(
            [*dependencies, claim],
            events,
        )
        return any("cause window ends after effect window" in item for item in errors)
    return True
