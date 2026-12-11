"""Run a callable Verifier against an immutable eval set."""

from __future__ import annotations

import copy
import inspect
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import validate as contracts

from .freeze import check_frozen
from .metrics import Aggregate, aggregate_metrics


class VersionRequired(ValueError):
    pass


EvalVersionRequired = VersionRequired


class FakeVerificationImpossible(ValueError):
    pass


class VerifierAdapter:
    def __init__(self, function: Any, *, version: str | None = None) -> None:
        if not callable(function):
            raise TypeError("VerifierAdapter requires a callable")
        self.function = function
        self.version = version
        self._keyword_events: bool | None = None

    def _uses_keyword_events(self) -> bool:
        if self._keyword_events is None:
            try:
                parameters = inspect.signature(self.function).parameters
            except (TypeError, ValueError):
                parameters = {}
            events = parameters.get("events")
            self._keyword_events = (
                events is not None
                and events.kind
                in {inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY}
            ) or any(
                parameter.kind is inspect.Parameter.VAR_KEYWORD for parameter in parameters.values()
            )
        return self._keyword_events

    def __call__(self, claim: dict, events: list[dict]) -> dict:
        if self._uses_keyword_events():
            return self.function(claim, events=events)
        return self.function(claim, events)


@dataclass(frozen=True, slots=True)
class FailureRecord:
    label_id: str
    claim_id: str
    expected: dict
    observed: dict
    claim: dict


@dataclass(slots=True)
class HarnessRun:
    set_id: str
    set_version: str
    verifier_version: str
    split: str
    metrics: dict[str, dict[str, Aggregate]]
    failures: list[FailureRecord] = field(default_factory=list)
    outcomes: list[dict[str, Any]] = field(default_factory=list)
    rewrite_attempts_by_label: dict[str, int] = field(default_factory=dict)
    freeze_note: str | None = None

    def to_dict(self) -> dict[str, Any]:
        def rate_dict(rate):
            return {
                "numerator": rate.numerator,
                "denominator": rate.denominator,
                "value": rate.value,
            }

        def aggregate_dict(value: Aggregate):
            return {
                "catch_rate": rate_dict(value.catch_rate),
                "false_reject_rate": rate_dict(value.false_reject_rate),
                "precision": rate_dict(value.precision),
                "attribution": rate_dict(value.attribution),
                "rewrite": rate_dict(value.rewrite),
                "catch_interval": list(value.catch_interval),
                "false_reject_interval": list(value.false_reject_interval),
            }

        return {
            "set_id": self.set_id,
            "set_version": self.set_version,
            "verifier_version": self.verifier_version,
            "split": self.split,
            "metrics": _serialise_metrics(self.metrics),
            "failures": [
                {
                    "label_id": item.label_id,
                    "claim_id": item.claim_id,
                    "expected": item.expected,
                    "observed": item.observed,
                }
                for item in self.failures
            ],
            "rewrite_attempts_by_label": dict(self.rewrite_attempts_by_label),
            "freeze_note": self.freeze_note,
        }


def run_harness(
    manifest_path: str | Path,
    verifier: Any,
    *,
    split: str = "dev",
    verifier_version: str | None = None,
    require_set_version: bool = True,
    rewriter: Callable[[dict], dict] | None = None,
    max_rewrite_attempts: int = 3,
) -> HarnessRun:
    manifest, labels, streams, errors = contracts.load_eval_set(manifest_path)
    if errors:
        raise ValueError("invalid eval set: " + "; ".join(errors[:5]))
    if split not in {"dev", "test"}:
        raise ValueError("split must be dev or test")
    freeze_note = None
    if split == "test":
        if require_set_version and not manifest.get("set_version"):
            raise VersionRequired("test split requires a set_version")
        if not verifier_version:
            raise VersionRequired("test split requires a verifier version")
        freeze_note = check_frozen(manifest_path)
    adapter = (
        verifier
        if isinstance(verifier, VerifierAdapter)
        else VerifierAdapter(verifier, version=verifier_version)
    )
    outcomes: list[dict[str, Any]] = []
    failures: list[FailureRecord] = []
    rewrite_attempts: dict[str, int] = {}
    for label in labels:
        if label["split"] != split:
            continue
        observed = adapter(label["claim"], streams[label["claim"]["match_id"]])
        if not isinstance(observed, dict) or contracts.validate_verdict(observed):
            raise FakeVerificationImpossible(f"invalid verdict for {label['label_id']}")
        if (
            observed["claim_id"] != label["claim"]["claim_id"]
            or observed["match_id"] != label["claim"]["match_id"]
        ):
            raise FakeVerificationImpossible(f"invalid verdict identity for {label['label_id']}")
        expected = label["expected"]
        rewrite = None
        attempts = 0
        if expected["status"] == "rejected" and expected.get("rewritable") and rewriter:
            claim = copy.deepcopy(label["claim"])
            for _attempts in range(1, max_rewrite_attempts + 1):
                attempts = _attempts
                claim = rewriter(claim)
                verdict = adapter(claim, streams[claim["match_id"]])
                if verdict["status"] == "verified":
                    rewrite = True
                    break
            rewrite_attempts[label["label_id"]] = attempts
            rewrite = bool(rewrite)
        row = {
            "label_id": label["label_id"],
            "split": split,
            "operator": label.get("corruption", {}).get("operator", label["origin"]),
            "difficulty": label["difficulty"],
            "expected": expected["status"],
            "observed": observed["status"],
            "codes": list(observed.get("failure_codes", [])),
            "expected_codes": list(expected.get("failure_codes", [])),
            "rewrite": rewrite,
        }
        outcomes.append(row)
        if observed["status"] != expected["status"]:
            failures.append(
                FailureRecord(
                    label_id=label["label_id"],
                    claim_id=label["claim"]["claim_id"],
                    expected={"status": expected["status"]},
                    observed=observed,
                    claim=copy.deepcopy(label["claim"]),
                )
            )
    return HarnessRun(
        set_id=manifest["set_id"],
        set_version=manifest["set_version"],
        verifier_version=verifier_version or getattr(verifier, "version", "unknown"),
        split=split,
        metrics=aggregate_metrics(outcomes, split),
        failures=failures,
        outcomes=outcomes,
        rewrite_attempts_by_label=rewrite_attempts,
        freeze_note=freeze_note,
    )


def _import_object(module_path: str) -> Any:
    from importlib import import_module

    parts = module_path.split(".")
    error: ModuleNotFoundError | None = None
    for split in range(len(parts), 0, -1):
        try:
            module = import_module(".".join(parts[:split]))
        except ModuleNotFoundError as exc:
            if exc.name != ".".join(parts[:split]):
                raise
            error = exc
            continue
        value: Any = module
        for part in parts[split:]:
            value = getattr(value, part)
        return value
    raise error or ModuleNotFoundError(module_path)


def import_verifier(module_path: str) -> Any:
    value = _import_object(module_path)
    return getattr(value, "verify_claim", value) if not isinstance(value, type) else value


def import_rewriter(module_path: str) -> Any:
    value = _import_object(module_path)
    return getattr(value, "rewrite", value) if not isinstance(value, type) else value


def _serialise_metrics(metrics: dict[str, Any]) -> dict[str, Any]:
    def rate(rate_value):
        return {
            "numerator": rate_value.numerator,
            "denominator": rate_value.denominator,
            "value": rate_value.value,
        }

    def aggregate(value: Aggregate):
        return {
            "catch_rate": rate(value.catch_rate),
            "false_reject_rate": rate(value.false_reject_rate),
            "precision": rate(value.precision),
            "attribution": rate(value.attribution),
            "rewrite": rate(value.rewrite),
            "catch_interval": list(value.catch_interval),
            "false_reject_interval": list(value.false_reject_interval),
        }

    serialised: dict[str, Any] = {}
    for group, values in metrics.items():
        if group == "matrix":
            serialised[group] = {
                f"{operator}:{difficulty}": aggregate(value)
                for (operator, difficulty), value in values.items()
            }
        elif group == "difficulty":
            serialised[group] = {
                level: {key: aggregate(value) for key, value in inner.items()}
                for level, inner in values.items()
            }
        else:
            serialised[group] = {
                key: (
                    {inner_key: aggregate(inner_value) for inner_key, inner_value in value.items()}
                    if isinstance(value, dict)
                    else aggregate(value)
                )
                for key, value in values.items()
            }
    return serialised
