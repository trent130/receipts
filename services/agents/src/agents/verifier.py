"""Verifier boundary, deterministic contract verifier and fixture stubs.

Spec 03 owns the production Verifier. Until it merges, this lane uses
:class:`ContractVerifier`: the deterministic layer of the spec 03 design
(evidence resolution, as-of discipline, assertion support, numeric recomputation
with ``stats_ref``, causal plausibility and the numeric/name pre-pass of
rendering entailment). It never emits ``verified`` when an applicable check
could not run, and it never invents a failure for an unavailable judge: judge
checks are not part of this offline stand-in and are documented as such.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Protocol

import stats_ref
import validate as contracts

from receipts_common.io import ContractViolation

from .ids import ClaimIdAllocator

VERIFIER_VERSION = "0.1.0"
CHECK_ORDER = (
    "evidence_resolves",
    "evidence_within_as_of",
    "evidence_supports_assertion",
    "assertion_numeric_match",
    "causal_precedence",
    "causal_plausibility",
    "rendering_entails_assertion",
    "translation_fidelity",
)


class Verifier(Protocol):
    def verify(
        self,
        claim: dict,
        *,
        attempt: int,
        events: list[dict],
        snapshots: list[dict],
    ) -> dict: ...


def _satisfies(op: str, observed: float, value: float, tolerance: float | None) -> bool:
    eps = 1e-9
    return {
        "eq": abs(observed - value) <= eps,
        "approx": abs(observed - value) <= (tolerance or 0) + eps,
        "gt": observed > value,
        "gte": observed >= value - eps,
        "lt": observed < value,
        "lte": observed <= value + eps,
    }[op]


def _check(
    name: str,
    status: str,
    *,
    lang: str | None = None,
    expected=None,
    observed=None,
    detail: str | None = None,
) -> dict:
    result: dict = {"check": name, "status": status}
    if lang is not None:
        result["lang"] = lang
    if expected is not None:
        result["expected"] = expected
    if observed is not None:
        result["observed"] = observed
    if detail is not None:
        result["detail"] = detail[:300]
    return result


def _subject_ids(assertion: dict) -> list[dict]:
    subjects = []
    for key in ("subject", "left", "right"):
        if key in assertion:
            subjects.append(assertion[key])
    return subjects


def assert_verdict_ownership(claim: dict, verdict: dict) -> None:
    """A verdict must judge the claim it was requested for, never another one."""
    if verdict["claim_id"] != claim["claim_id"] or verdict["match_id"] != claim["match_id"]:
        raise ContractViolation(
            "verdicts", ["claim_id: verdict does not belong to the claim it judges"]
        )


class ContractVerifier:
    """Deterministic stand-in for spec 03's Verifier, built on the frozen contracts."""

    def __init__(self, ids: ClaimIdAllocator | None = None) -> None:
        self.ids = ids or ClaimIdAllocator()

    # ------------------------------------------------------------------ entry
    def verify(self, claim, *, attempt, events, snapshots):
        errors = contracts.validate_claim(claim)
        if errors:
            raise ContractViolation("claims", errors)
        if not events:
            raise ValueError("verifier needs the event stream")
        checks: list[dict] = []
        checks.append(self._evidence_resolves(claim, events, snapshots))
        checks.append(self._evidence_within_as_of(claim, events))
        checks.append(self._evidence_supports_assertion(claim, events, snapshots))
        checks.append(self._assertion_numeric_match(claim, events))
        checks.extend(self._causal_checks(claim, events))
        checks.extend(self._rendering_checks(claim, events))
        if len(checks) > 16:
            checks = checks[:15] + [
                _check(
                    "rendering_entails_assertion",
                    "fail",
                    detail="too many checks for one verdict; split the claim",
                )
            ]

        failing = [check for check in checks if check["status"] == "fail"]
        failure_codes = _failure_codes(failing)
        status = "rejected" if failing else "verified"
        verdict = {
            "schema_version": "1.0.0",
            "verdict_id": self.ids.allocate("verdict", claim["match_id"]),
            "claim_id": claim["claim_id"],
            "match_id": claim["match_id"],
            "attempt": attempt,
            "verifier": {
                "version": VERIFIER_VERSION,
                "stats_engine_version": stats_ref.STATS_ENGINE_VERSION,
                "judge_deployment": None,
            },
            "status": status,
            "checks": checks,
            "failure_codes": failure_codes,
            "latency_ms": 0,
        }
        if status == "rejected":
            verdict["rewrite_hint"] = _rewrite_hint(failing)
        errors = contracts.validate_verdict(verdict)
        if errors:
            raise ContractViolation("verdicts", errors)
        return verdict

    # ------------------------------------------------------------------ checks
    @staticmethod
    def _evidence_resolves(claim, events, snapshots) -> dict:
        by_id = {event["event_id"]: event for event in events}
        snaps = {snapshot["snapshot_id"]: snapshot for snapshot in snapshots}
        for evidence in claim["evidence"]:
            if evidence["kind"] == "event":
                if evidence["event_id"] not in by_id:
                    return _check(
                        "evidence_resolves",
                        "fail",
                        expected=evidence["event_id"],
                        detail=f"evidence {evidence['event_id']} is not in the stream",
                    )
            elif evidence["kind"] == "seq_range":
                if evidence["from_seq"] < 1 or evidence["from_seq"] > evidence["to_seq"]:
                    return _check(
                        "evidence_resolves",
                        "fail",
                        detail="seq_range from_seq is after to_seq",
                    )
                if evidence["to_seq"] > len(events):
                    return _check(
                        "evidence_resolves",
                        "fail",
                        detail=f"seq_range ends at {evidence['to_seq']} beyond the stream",
                    )
            elif evidence["kind"] == "metric_snapshot":
                snapshot = snaps.get(evidence["snapshot_id"])
                if snapshot is None:
                    return _check(
                        "evidence_resolves",
                        "fail",
                        detail=f"snapshot {evidence['snapshot_id']} does not exist",
                    )
                if snapshot["as_of_seq"] != evidence["as_of_seq"]:
                    return _check(
                        "evidence_resolves",
                        "fail",
                        expected=snapshot["as_of_seq"],
                        observed=evidence["as_of_seq"],
                        detail="evidence as_of_seq differs from the snapshot's",
                    )
        return _check("evidence_resolves", "pass")

    @staticmethod
    def _evidence_within_as_of(claim, events) -> dict:
        as_of_seq = claim["as_of_seq"]
        if as_of_seq > len(events):
            return _check(
                "evidence_within_as_of",
                "fail",
                detail=f"as_of_seq {as_of_seq} is beyond the stream",
            )
        as_of_time = events[as_of_seq - 1]["match_time_ms"]
        by_id = {event["event_id"]: event for event in events}
        for evidence in claim["evidence"]:
            if evidence["kind"] == "event":
                event = by_id.get(evidence["event_id"])
                if event is not None and event["seq"] > as_of_seq:
                    return _check(
                        "evidence_within_as_of",
                        "fail",
                        observed=event["seq"],
                        expected=as_of_seq,
                        detail=f"evidence {event['event_id']} is newer than as_of_seq",
                    )
            elif evidence["kind"] == "seq_range" and evidence["to_seq"] > as_of_seq:
                return _check(
                    "evidence_within_as_of",
                    "fail",
                    observed=evidence["to_seq"],
                    expected=as_of_seq,
                    detail="seq_range is newer than as_of_seq",
                )
            elif evidence["kind"] == "metric_snapshot" and evidence["as_of_seq"] > as_of_seq:
                return _check(
                    "evidence_within_as_of",
                    "fail",
                    observed=evidence["as_of_seq"],
                    expected=as_of_seq,
                    detail="snapshot evidence is newer than as_of_seq",
                )
        for window in _windows_of(claim["assertion"]):
            if window["to_ms"] > as_of_time:
                return _check(
                    "evidence_within_as_of",
                    "fail",
                    observed=window["to_ms"],
                    expected=as_of_time,
                    detail="window ends after the as_of event",
                )
        return _check("evidence_within_as_of", "pass")

    @staticmethod
    def _evidence_supports_assertion(claim, events, snapshots) -> dict:
        assertion = claim["assertion"]
        kind = assertion["kind"]
        if kind == "causal_explanation":
            return _check(
                "evidence_supports_assertion",
                "skipped",
                detail="causal claims are covered by causal checks",
            )
        by_id = {event["event_id"]: event for event in events}
        cited: list[dict] = []
        for evidence in claim["evidence"]:
            if evidence["kind"] == "event" and evidence["event_id"] in by_id:
                cited.append(by_id[evidence["event_id"]])
            elif evidence["kind"] == "seq_range":
                cited.extend(events[evidence["from_seq"] - 1 : evidence["to_seq"]])
        snapshot_refs = [e for e in claim["evidence"] if e["kind"] == "metric_snapshot"]
        if not cited and not snapshot_refs:
            return _check(
                "evidence_supports_assertion",
                "fail",
                detail="no event, seq_range or snapshot evidence cited",
            )
        if kind == "event_occurred":
            window = assertion["window"]
            typed = [e for e in cited if e["type"] == assertion["event_type"]]
            if not typed:
                return _check(
                    "evidence_supports_assertion",
                    "fail",
                    detail=f"cited evidence has no {assertion['event_type']} event",
                )
            in_window = [
                e for e in typed if window["from_ms"] <= e["match_time_ms"] <= window["to_ms"]
            ]
            if not in_window:
                return _check(
                    "evidence_supports_assertion",
                    "fail",
                    detail=f"the cited {assertion['event_type']} is outside the claim window",
                )
            subject = assertion.get("subject")
            if subject is not None:
                if subject["entity_type"] == "player":
                    matching = [e for e in in_window if e.get("player_id") == subject["entity_id"]]
                    if not matching:
                        return _check(
                            "evidence_supports_assertion",
                            "fail",
                            detail=f"the cited event is not by player {subject['entity_id']}",
                        )
                    in_window = matching
                elif subject["entity_type"] == "team":
                    matching = [e for e in in_window if e.get("team_id") == subject["entity_id"]]
                    if not matching:
                        return _check(
                            "evidence_supports_assertion",
                            "fail",
                            detail=f"the cited event is not by team {subject['entity_id']}",
                        )
                    in_window = matching
            attributes = assertion.get("attributes", {})
            if not any(
                all(event["payload"].get(key) == value for key, value in attributes.items())
                for event in in_window
            ):
                return _check(
                    "evidence_supports_assertion",
                    "fail",
                    detail=f"the cited event payload does not match {sorted(attributes)}",
                )
            return _check("evidence_supports_assertion", "pass")

        subjects = _subject_ids(assertion)
        if not subjects:
            return _check("evidence_supports_assertion", "pass")
        window = assertion.get("window") or assertion.get("comparison_window")
        # A seq_range is evidence about a whole stream segment, not about one subject:
        # the numeric check then recomputes each subject's value from that segment.
        has_range = any(e["kind"] == "seq_range" for e in claim["evidence"])
        for subject in subjects:
            in_window = [
                e
                for e in cited
                if window is None or window["from_ms"] <= e["match_time_ms"] <= window["to_ms"]
            ]
            involved = has_range or any(
                (subject["entity_type"] == "player" and e.get("player_id") == subject["entity_id"])
                or (subject["entity_type"] == "team" and e.get("team_id") == subject["entity_id"])
                for e in in_window
            ) or any(
                snapshot["as_of_seq"] == evidence["as_of_seq"]
                and (window is None or snapshot["window"] == window)
                for evidence in snapshot_refs
                for snapshot in snapshots
                if snapshot["snapshot_id"] == evidence["snapshot_id"]
            )
            if not involved:
                return _check(
                    "evidence_supports_assertion",
                    "fail",
                    detail=f"cited evidence never involves {subject['entity_type']} "
                    f"{subject['entity_id']} inside the window",
                )
        return _check("evidence_supports_assertion", "pass")

    @staticmethod
    def _assertion_numeric_match(claim, events) -> dict:
        assertion = claim["assertion"]
        kind = assertion["kind"]
        if kind not in {"metric_value", "metric_comparison", "metric_trend"}:
            return _check("assertion_numeric_match", "skipped")
        context = stats_ref.StatsContext(events, claim["as_of_seq"])
        if kind == "metric_value":
            observed = context.metric(
                assertion["subject"], assertion["metric"], assertion["window"]
            )
            if observed is None:
                return _check(
                    "assertion_numeric_match",
                    "fail",
                    detail=f"{assertion['metric']} is undefined in this window",
                )
            if not _satisfies(
                assertion["op"], observed, assertion["value"], assertion.get("tolerance")
            ):
                return _check(
                    "assertion_numeric_match",
                    "fail",
                    expected=assertion["value"],
                    observed=observed,
                    detail="recomputed value does not satisfy the assertion",
                )
            return _check("assertion_numeric_match", "pass", observed=observed)
        if kind == "metric_comparison":
            left = context.metric(assertion["left"], assertion["metric"], assertion["window"])
            right = context.metric(assertion["right"], assertion["metric"], assertion["window"])
            if left is None or right is None:
                return _check(
                    "assertion_numeric_match",
                    "fail",
                    detail=f"{assertion['metric']} is undefined for one side in this window",
                )
            ok = {
                "greater": left > right,
                "less": left < right,
                "roughly_equal": abs(left - right)
                <= max(assertion.get("margin_min", 0.0), 0.1 * max(abs(left), abs(right), 1.0)),
            }[assertion["relation"]]
            if (
                ok
                and assertion.get("margin_min") is not None
                and assertion["relation"] != "roughly_equal"
            ):
                ok = abs(left - right) >= assertion["margin_min"] - 1e-9
            if not ok:
                return _check(
                    "assertion_numeric_match",
                    "fail",
                    expected=assertion["relation"],
                    observed=f"{left:.4f} vs {right:.4f}",
                    detail="recomputed comparison does not satisfy the assertion",
                )
            return _check("assertion_numeric_match", "pass", observed=f"{left:.4f} vs {right:.4f}")
        baseline = context.metric(
            assertion["subject"], assertion["metric"], assertion["baseline_window"]
        )
        comparison = context.metric(
            assertion["subject"], assertion["metric"], assertion["comparison_window"]
        )
        if baseline is None or comparison is None:
            return _check(
                "assertion_numeric_match",
                "fail",
                detail=f"{assertion['metric']} is undefined in one of the trend windows",
            )
        tolerance = assertion.get("min_relative_change", 0.0)
        denominator = max(abs(baseline), 1e-9)
        relative = (comparison - baseline) / denominator
        ok = {
            "increase": relative >= tolerance - 1e-9,
            "decrease": relative <= -tolerance + 1e-9,
            "stable": abs(relative) <= tolerance + 1e-9,
        }[assertion["direction"]]
        if not ok:
            return _check(
                "assertion_numeric_match",
                "fail",
                expected=assertion["direction"],
                observed=f"{baseline:.4f} -> {comparison:.4f}",
                detail="recomputed trend does not satisfy the assertion",
            )
        return _check(
            "assertion_numeric_match", "pass", observed=f"{baseline:.4f} -> {comparison:.4f}"
        )

    @staticmethod
    def _causal_checks(claim, events) -> list[dict]:
        if claim["assertion"]["kind"] != "causal_explanation":
            return [
                _check("causal_precedence", "skipped"),
                _check("causal_plausibility", "skipped"),
            ]
        # Dependencies are other claims, which this stub cannot resolve; fail closed.
        return [
            _check(
                "causal_precedence",
                "fail",
                detail="dependency verdicts are unavailable to the contract verifier",
            ),
            _check(
                "causal_plausibility",
                "fail",
                detail="registered causal patterns need the claim registry",
            ),
        ]

    def _rendering_checks(self, claim, events) -> list[dict]:
        metadata = events[0]["payload"]
        english = next((r for r in claim["renderings"] if r["lang"] == "en"), None)
        checks = [
            self._entailment_check(claim, english, metadata, events)
            if english
            else _check(
                "rendering_entails_assertion",
                "fail",
                lang="en",
                detail="claim has no English rendering",
            )
        ]
        others = [r for r in claim["renderings"] if r["lang"] != "en"]
        if len(others) > 9:
            return checks + [
                _check(
                    "translation_fidelity", "fail", detail="too many translations for one verdict"
                )
            ]
        english_text = english["text"] if english else ""
        for rendering in others:
            checks.append(self._translation_check(claim, rendering, english_text, metadata))
        return checks

    def _entailment_check(self, claim, rendering, metadata, events) -> dict:
        supported = _supported_numbers(claim, metadata, events)
        numbers = _numbers(rendering["text"])
        unsupported = sorted(number for number in numbers if number not in supported)
        score = _score_pair(rendering["text"])
        if score is not None:
            scored = _recomputed_score(claim, events)
            if scored is not None and score != scored:
                return _check(
                    "rendering_entails_assertion",
                    "fail",
                    lang=rendering["lang"],
                    expected="{}-{}".format(*scored),
                    observed="{}-{}".format(*score),
                    detail="the score in the rendering contradicts the recomputed score",
                )
        if unsupported:
            return _check(
                "rendering_entails_assertion",
                "fail",
                lang=rendering["lang"],
                observed=", ".join(str(n) for n in unsupported),
                detail=f"rendering mentions {unsupported}, which no assertion or evidence supports",
            )
        unknown_names = _unsupported_names(claim, rendering["text"], metadata, events)
        if unknown_names:
            return _check(
                "rendering_entails_assertion",
                "fail",
                lang=rendering["lang"],
                observed=", ".join(unknown_names),
                detail=f"rendering mentions {unknown_names}, which the assertion does not",
            )
        return _check("rendering_entails_assertion", "pass", lang=rendering["lang"])

    @staticmethod
    def _translation_check(claim, rendering, english_text, metadata) -> dict:
        source_numbers = _number_tokens(english_text)
        translated_numbers = _number_tokens(rendering["text"])
        if Counter(source_numbers) != Counter(translated_numbers):
            return _check(
                "translation_fidelity",
                "fail",
                lang=rendering["lang"],
                expected=", ".join(sorted(source_numbers)),
                observed=", ".join(sorted(translated_numbers)),
                detail="numbers changed in translation",
            )
        source_names = _name_tokens(english_text, metadata)
        translated_names = _name_tokens(rendering["text"], metadata)
        if Counter(source_names) != Counter(translated_names):
            return _check(
                "translation_fidelity",
                "fail",
                lang=rendering["lang"],
                expected=", ".join(sorted(source_names)),
                observed=", ".join(sorted(translated_names)),
                detail="names changed in translation",
            )
        return _check("translation_fidelity", "pass", lang=rendering["lang"])


class AlwaysAcceptVerifier:
    """Fixture stub for workflow tests and offline integration before spec 03 lands."""

    def __init__(self, ids: ClaimIdAllocator | None = None) -> None:
        self.ids = ids or ClaimIdAllocator()

    def verify(self, claim, *, attempt, events, snapshots):
        return {
            "schema_version": "1.0.0",
            "verdict_id": self.ids.allocate("verdict", claim["match_id"]),
            "claim_id": claim["claim_id"],
            "match_id": claim["match_id"],
            "attempt": attempt,
            "verifier": {
                "version": "0.1.0",
                "stats_engine_version": "0.1.0",
                "judge_deployment": None,
            },
            "status": "verified",
            "checks": [
                {"check": "evidence_resolves", "status": "pass"},
                {"check": "evidence_within_as_of", "status": "pass"},
            ],
            "failure_codes": [],
            "latency_ms": 0,
        }


class AlwaysRejectVerifier(AlwaysAcceptVerifier):
    """Fault-injection stub that fails closed with a useful rewrite hint."""

    def verify(self, claim, *, attempt, events, snapshots):
        verdict = super().verify(claim, attempt=attempt, events=events, snapshots=snapshots)
        verdict["status"] = "rejected"
        verdict["checks"] = [
            {
                "check": "rendering_entails_assertion",
                "status": "fail",
                "lang": "en",
            }
        ]
        verdict["failure_codes"] = ["rendering_adds_detail"]
        verdict["rewrite_hint"] = "Remove details not present in the assertion."
        return verdict


class CallableVerifier:
    """Adapter for a function that accepts a claim and returns a verdict draft."""

    def __init__(self, function, *, ids: ClaimIdAllocator | None = None) -> None:
        self.function = function
        self.ids = ids or ClaimIdAllocator()

    def verify(self, claim, *, attempt, events, snapshots):
        verdict = self.function(claim, attempt=attempt, events=events, snapshots=snapshots)
        verdict.setdefault("schema_version", "1.0.0")
        verdict.setdefault("verdict_id", self.ids.allocate("verdict", claim["match_id"]))
        verdict.setdefault("claim_id", claim["claim_id"])
        verdict.setdefault("match_id", claim["match_id"])
        verdict.setdefault("attempt", attempt)
        verdict.setdefault(
            "verifier",
            {
                "version": "0.1.0",
                "stats_engine_version": "0.1.0",
                "judge_deployment": None,
            },
        )
        verdict.setdefault("latency_ms", 0)
        return verdict


# ---------------------------------------------------------------------- helpers
def _windows_of(assertion: dict) -> list[dict]:
    if assertion["kind"] == "metric_trend":
        return [assertion["baseline_window"], assertion["comparison_window"]]
    window = assertion.get("window")
    return [window] if window else []


def _failure_codes(failing: list[dict]) -> list[str]:
    codes: list[str] = []
    for check in failing:
        name = check["check"]
        if name == "evidence_resolves":
            codes.append("evidence_not_found")
        elif name == "evidence_within_as_of":
            codes.append("future_leak")
        elif name == "evidence_supports_assertion":
            codes.append("missing_evidence")
        elif name == "assertion_numeric_match":
            codes.append("wrong_value")
        elif name in {"causal_precedence", "causal_plausibility"}:
            codes.append("unsupported_causal")
        elif name == "rendering_entails_assertion":
            if "contradicts" in check.get("detail", ""):
                codes.append("rendering_contradicts")
            else:
                codes.append("rendering_adds_detail")
        elif name == "translation_fidelity":
            codes.append("translation_drift")
    return list(dict.fromkeys(codes))


def _rewrite_hint(failing: list[dict]) -> str:
    check = failing[0]
    name = check["check"]
    detail = check.get("detail", "")
    hint = {
        "evidence_resolves": f"Cite evidence that exists in the stream. {detail}",
        "evidence_within_as_of": f"Use only events at or before as_of_seq. {detail}",
        "evidence_supports_assertion": f"Cite evidence that involves the claim's subject. {detail}",
        "assertion_numeric_match": f"Match the recomputed numbers. {detail}",
        "causal_precedence": "Wait for the cause and effect claims to verify first.",
        "causal_plausibility": "Only claim causality that a registered pattern supports.",
        "rendering_entails_assertion": (
            f"State only what the assertion and evidence support. {detail}"
        ),
        "translation_fidelity": f"Keep numbers and names unchanged. {detail}",
    }[name]
    return hint[:300]


_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_SCORE = re.compile(r"(\d+)\s*-\s*(\d+)")
_SHIRT = re.compile(r"No\.\s*(\d+)")


def _number_tokens(text: str) -> list[str]:
    return _NUMBER.findall(text) + _SHIRT.findall(text)


def _numbers(text: str) -> set[str]:
    return set(_number_tokens(text))


def _number_forms(value: float) -> set[str]:
    forms = set()
    for digits in range(0, 5):
        rendered = f"{value:.{digits}f}"
        forms.add(rendered)
        if rendered.endswith("0"):
            forms.add(rendered.rstrip("0").rstrip("."))
    if float(value).is_integer():
        forms.add(str(int(value)))
    return forms


def _supported_numbers(claim, metadata, events) -> set[str]:
    assertion = claim["assertion"]
    supported: set[str] = set()
    for key in ("value", "tolerance", "margin_min", "min_relative_change"):
        if isinstance(assertion.get(key), (int, float)):
            supported |= _number_forms(float(assertion[key]))
    roster = {p["player_id"]: p for p in metadata["players"]}
    teams = {t["team_id"]: t for t in metadata["teams"]}
    by_id = {event["event_id"]: event for event in events}
    cited = []
    for evidence in claim["evidence"]:
        if evidence["kind"] == "event":
            event = by_id.get(evidence["event_id"])
            if event is not None:
                cited.append(event)
        elif evidence["kind"] == "seq_range":
            cited.extend(events[evidence["from_seq"] - 1 : evidence["to_seq"]])
    for event in cited:
        supported.add(str(event["seq"]))
        if event.get("player_id") in roster:
            supported.add(str(roster[event["player_id"]]["shirt_number"]))
        for value in event["payload"].values():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                supported |= _number_forms(float(value))
    as_of = min(claim["as_of_seq"], len(events))
    context = stats_ref.StatsContext(events, as_of)
    for subject in _subject_ids(assertion):
        metric = assertion.get("metric")
        window = assertion.get("window") or assertion.get("comparison_window")
        if metric and window:
            value = context.metric(subject, metric, window)
            if value is not None:
                supported |= _number_forms(value)
        if subject["entity_type"] == "team":
            goals = context.metric(
                subject, "goals", {"from_ms": 0, "to_ms": events[as_of - 1]["match_time_ms"]}
            )
            if goals is not None:
                supported |= _number_forms(goals)
        if subject["entity_type"] == "player" and subject["entity_id"] in roster:
            supported.add(str(roster[subject["entity_id"]]["shirt_number"]))
    for team in teams.values():
        supported.add(str(team["short_name"]))
    return supported


def _score_pair(text: str) -> tuple[int, int] | None:
    match = _SCORE.search(text)
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2))


def _recomputed_score(claim, events) -> tuple[int, int] | None:
    assertion = claim["assertion"]
    if assertion["kind"] != "metric_comparison" or assertion["metric"] != "goals":
        return None
    as_of = min(claim["as_of_seq"], len(events))
    context = stats_ref.StatsContext(events, as_of)
    window = assertion["window"]
    left = context.metric(assertion["left"], "goals", window)
    right = context.metric(assertion["right"], "goals", window)
    if left is None or right is None:
        return None
    return int(left), int(right)


def _name_tokens(text: str, metadata) -> list[str]:
    names = {player["name"] for player in metadata["players"]}
    names |= {team["name"] for team in metadata["teams"]}
    tokens: list[str] = []
    for name in sorted(names, key=len, reverse=True):
        tokens.extend([name] * text.count(name))
    return tokens


def _names_in(text: str, metadata) -> set[str]:
    return set(_name_tokens(text, metadata))


def _unsupported_names(claim, text: str, metadata, events) -> list[str]:
    mentionable: set[str] = set()
    assertion = claim["assertion"]
    teams = {t["team_id"]: t for t in metadata["teams"]}
    players = {p["player_id"]: p for p in metadata["players"]}
    for subject in _subject_ids(assertion):
        if subject["entity_type"] == "team" and subject["entity_id"] in teams:
            mentionable.add(teams[subject["entity_id"]]["name"])
        if subject["entity_type"] == "player" and subject["entity_id"] in players:
            mentionable.add(players[subject["entity_id"]]["name"])
    by_id = {event["event_id"]: event for event in events}
    for evidence in claim["evidence"]:
        if evidence["kind"] == "seq_range":
            mentionable |= {team["name"] for team in metadata["teams"]}
        elif evidence["kind"] == "event" and evidence["event_id"] in by_id:
            event = by_id[evidence["event_id"]]
            if event.get("player_id") in players:
                mentionable.add(players[event["player_id"]]["name"])
            if event.get("team_id") in teams:
                mentionable.add(teams[event["team_id"]]["name"])
    return sorted(_names_in(text, metadata) - mentionable)
