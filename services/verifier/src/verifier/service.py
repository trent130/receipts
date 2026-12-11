"""Claim verification: deterministic checks first, optional judge second."""

from __future__ import annotations

import copy
import math
import re
import time
from collections.abc import Mapping
from typing import Any

import stats_ref
import validate as contracts

from receipts_common.ids import IdAllocator
from receipts_common.llm import LLMClient, LLMError
from receipts_common.store import DocumentStore

from .causal import pattern_matches, precedence
from .checks import attribution_code, numeric_result
from .facts import Roster, roster_from_events
from .hints import hint_for
from .judge import Judge
from .rendering import numeric_finding

VERIFIER_VERSION = "0.1.0"


class VerifierUnavailable(RuntimeError):
    """The judge could not decide; callers must retry and emit no verdict."""


class RewriteLimitReached(RuntimeError):
    """The claim lineage already used the contract's maximum attempt number."""


def _entity_matches(event: Mapping[str, Any], subject: Mapping[str, Any] | None) -> bool:
    if subject is None:
        return True
    if subject["entity_type"] == "player":
        return event.get("player_id") == subject["entity_id"]
    if subject["entity_type"] == "team":
        return event.get("team_id") == subject["entity_id"]
    return True


def _attributes_match(event: Mapping[str, Any], attributes: Mapping[str, Any]) -> bool:
    return all(event.get("payload", {}).get(key) == value for key, value in attributes.items())


class Verifier:
    def __init__(
        self,
        *,
        events: list[dict],
        claims: list[dict],
        snapshots: list[dict] | None = None,
        store: DocumentStore | None = None,
        bus=None,
        llm: LLMClient | None = None,
        ids: IdAllocator | None = None,
    ) -> None:
        if not events:
            raise ValueError("events cannot be empty")
        self.events = copy.deepcopy(events)
        self.claims = {claim["claim_id"]: copy.deepcopy(claim) for claim in claims}
        self.snapshots = copy.deepcopy(snapshots or [])
        self.store = store
        self.bus = bus
        self.ids = ids or IdAllocator()
        self.judge = Judge(llm) if llm is not None else None
        self.roster: Roster = roster_from_events(self.events)
        self._verdicts: dict[tuple[str, int], dict] = {}
        self._checking: set[str] = set()
        if store is not None:
            for verdict in store.list_documents("verdicts"):
                self._verdicts[(verdict["claim_id"], verdict["attempt"])] = verdict

    def check(self, claim: Mapping[str, Any]) -> dict[str, Any] | None:
        started = time.perf_counter()
        claim = copy.deepcopy(dict(claim))
        cached = self._existing_verdict(claim)
        if cached is not None:
            return cached
        if claim["claim_id"] in self._checking:
            raise RuntimeError(f"cyclic claim dependency at {claim['claim_id']}")
        self._checking.add(claim["claim_id"])
        try:
            return self._check_uncached(claim, started)
        finally:
            self._checking.discard(claim["claim_id"])

    def _check_uncached(self, claim: dict[str, Any], started: float) -> dict[str, Any] | None:
        attempt = self._attempt(claim)
        checks: list[dict[str, Any]] = []
        failures: list[str] = []
        hint: str | None = None
        events_by_id = {event["event_id"]: event for event in self.events}
        snapshots_by_id = {snapshot["snapshot_id"]: snapshot for snapshot in self.snapshots}

        resolve_fail = _resolve_failure(
            claim, events_by_id, self.snapshots, max(event["seq"] for event in self.events)
        )
        checks.append({"check": "evidence_resolves", "status": "fail" if resolve_fail else "pass"})
        if resolve_fail:
            failures.append("evidence_not_found")
            hint = resolve_fail

        future_fail = _future_failure(claim, self.events, self.snapshots)
        checks.append(
            {"check": "evidence_within_as_of", "status": "fail" if future_fail else "pass"}
        )
        if future_fail:
            failures.append("future_leak")
            hint = hint or future_fail

        support_fail, support_code, support_applies = _support_failure(
            claim, events_by_id, snapshots_by_id
        )
        if support_applies:
            checks.append(
                {
                    "check": "evidence_supports_assertion",
                    "status": "fail" if support_fail else "pass",
                    **({"detail": support_fail[:300]} if support_fail else {}),
                }
            )
        if support_fail:
            failures.append(support_code)
            hint = hint or support_fail

        kind = claim["assertion"]["kind"]
        observed: Any = None
        if kind in {"metric_value", "metric_comparison", "metric_trend"}:
            ok, observed, detail = numeric_result(
                self.events, claim["assertion"], claim["as_of_seq"]
            )
            code = {
                "metric_value": "wrong_value",
                "metric_comparison": "wrong_comparison",
                "metric_trend": "wrong_trend_direction",
            }[kind]
            checks.append(
                {
                    "check": "assertion_numeric_match",
                    "status": "pass" if ok else "fail",
                    **(
                        {"observed": _verdict_observed(observed), "detail": detail[:300]}
                        if detail
                        else {}
                    ),
                }
            )
            if not ok:
                failures.append(code)
                hint = hint or detail

        dependency_time_ranges: list[tuple[int, int]] = []
        if kind == "causal_explanation":
            cause_id = claim["assertion"]["cause_claim_id"]
            effect_id = claim["assertion"]["effect_claim_id"]
            if not self._ensure_dependencies(claim, (cause_id, effect_id)):
                return None
            cause = self.claims.get(cause_id)
            effect = self.claims.get(effect_id)
            for dependency in (cause, effect):
                if dependency:
                    dependency_time_ranges.extend(
                        (window["from_ms"], window["to_ms"])
                        for window in _windows(dependency["assertion"])
                    )
            dependencies_ok = (
                set(claim.get("depends_on", [])) == {cause_id, effect_id}
                and self._dependency_verified(cause_id)
                and self._dependency_verified(effect_id)
            )
            order_ok = bool(cause and effect and dependencies_ok and precedence(cause, effect))
            checks.append({"check": "causal_precedence", "status": "pass" if order_ok else "fail"})
            if not order_ok:
                failures.append("causal_order_violation")
                hint = hint or (
                    "cause window ends after the effect window"
                    if dependencies_ok
                    else "verify the cause and effect claims first"
                )
            plausible = bool(cause and effect and pattern_matches(cause, effect, self.events))
            checks.append(
                {"check": "causal_plausibility", "status": "pass" if plausible else "fail"}
            )
            if not plausible:
                failures.append("unsupported_causal")
                hint = hint or "The claim does not match a registered causal pattern."

        english = next(r for r in claim["renderings"] if r["lang"] == "en")
        translation_needs_judge: list[dict[str, Any]] = []
        translation_checks: list[dict[str, Any]] = []
        translation_failures: list[str] = []
        translation_hint: str | None = None
        for rendering in claim["renderings"]:
            if rendering["lang"] == "en":
                continue
            drift = _translation_deterministic_failure(english["text"], rendering, self.roster)
            if drift:
                translation_checks.append(
                    {"check": "translation_fidelity", "status": "fail", "lang": rendering["lang"]}
                )
                translation_failures.append("translation_drift")
                translation_hint = translation_hint or drift
            elif self.judge is None:
                translation_checks.append(
                    {"check": "translation_fidelity", "status": "pass", "lang": rendering["lang"]}
                )
            else:
                translation_needs_judge.append(rendering)

        evidence_events = [
            events_by_id[event["event_id"]]
            for event in claim["evidence"]
            if event["kind"] == "event" and event["event_id"] in events_by_id
        ]
        time_values = {event["match_time_ms"] for event in evidence_events}
        time_values.update(
            bound
            for window in _windows(claim["assertion"])
            for bound in (window["from_ms"], window["to_ms"])
        )
        finding = numeric_finding(
            english["text"],
            claim["assertion"],
            roster_numbers=set(self.roster.shirt_numbers),
            observed_values=_observed_values(observed),
            payload_values=_payload_numbers(evidence_events),
            time_values=time_values,
            time_ranges=[
                (window["from_ms"], window["to_ms"])
                for window in _windows(claim["assertion"])
            ]
            + dependency_time_ranges,
        )
        if finding:
            code, token = finding
            failures.append(code)
            hint = hint or f"the rendering's number {token!r} is not supported by the assertion"
            checks.append(
                {"check": "rendering_entails_assertion", "status": "fail", "lang": "en"}
            )
        elif failures or translation_failures:
            checks.append(
                {
                    "check": "rendering_entails_assertion",
                    "status": "pass",
                    "lang": "en",
                    "detail": "numeric pre-pass passed; judge not run: claim already rejected",
                }
            )
        elif self.judge is None:
            checks.append(
                {"check": "rendering_entails_assertion", "status": "pass", "lang": "en"}
            )
        else:
            facts = {
                "rendering": english,
                "observed": observed,
                "evidence": [
                    {
                        "event_id": event["event_id"],
                        "type": event["type"],
                        "match_time_ms": event["match_time_ms"],
                        "player_id": event.get("player_id"),
                        "team_id": event.get("team_id"),
                    }
                    for event in evidence_events
                ],
                "roster_names": sorted(self.roster.name_references(english["text"])),
            }
            try:
                result = self.judge.entailment(claim["assertion"], facts, english["text"])
            except LLMError:
                return None
            status = (
                "pass"
                if result["entails"]
                and not result["adds_unsupported_detail"]
                and not result["contradicts"]
                else "fail"
            )
            checks.append(
                {
                    "check": "rendering_entails_assertion",
                    "status": status,
                    "lang": "en",
                    "detail": result["reason"][:300],
                }
            )
            if status == "fail":
                code = (
                    "rendering_contradicts" if result["contradicts"] else "rendering_adds_detail"
                )
                failures.append(code)
                hint = hint or hint_for(code)

        checks.extend(translation_checks)
        failures.extend(translation_failures)
        hint = hint or translation_hint

        for index, rendering in enumerate(translation_needs_judge):
            if failures:
                checks.extend(
                    {
                        "check": "translation_fidelity",
                        "status": "pass",
                        "lang": pending["lang"],
                        "detail": (
                            "deterministic comparison passed; judge not run: claim already rejected"
                        ),
                    }
                    for pending in translation_needs_judge[index:]
                )
                break
            try:
                result = self.judge.translation(
                    english["text"], rendering["text"], rendering["lang"]
                )
            except LLMError:
                return None
            checks.append(
                {
                    "check": "translation_fidelity",
                    "status": "pass" if result["faithful"] else "fail",
                    "lang": rendering["lang"],
                    "detail": result["reason"][:300],
                }
            )
            if not result["faithful"]:
                failures.append("translation_drift")
                hint = hint or f"translation {rendering['lang']} changes meaning"

        verdict = {
            "schema_version": "1.0.0",
            "verdict_id": self.ids.allocate("verdict", claim["match_id"]),
            "claim_id": claim["claim_id"],
            "match_id": claim["match_id"],
            "attempt": attempt,
            "verifier": {
                "version": VERIFIER_VERSION,
                "stats_engine_version": stats_ref.STATS_ENGINE_VERSION,
                "judge_deployment": self.judge.deployment if self.judge else None,
            },
            "status": "rejected" if failures else "verified",
            "checks": checks,
            "failure_codes": list(dict.fromkeys(failures)),
            "latency_ms": max(0, round((time.perf_counter() - started) * 1000)),
        }
        if failures:
            verdict["rewrite_hint"] = (hint or hint_for(verdict["failure_codes"][0]))[:300]
        errors = contracts.validate_verdict(verdict)
        if errors:
            raise RuntimeError("verifier built an invalid verdict: " + "; ".join(errors))
        self._store(verdict)
        return verdict

    def _existing_verdict(self, claim: Mapping[str, Any]) -> dict | None:
        for (claim_id, _), verdict in self._verdicts.items():
            if claim_id == claim["claim_id"]:
                return copy.deepcopy(verdict)
        if self.store is not None:
            for verdict in self.store.list_documents("verdicts", claim["match_id"]):
                if verdict["claim_id"] == claim["claim_id"]:
                    self._verdicts[(verdict["claim_id"], verdict["attempt"])] = verdict
                    return copy.deepcopy(verdict)
        return None

    def _attempt(self, claim: Mapping[str, Any]) -> int:
        lineage = claim.get("supersedes")
        if not lineage:
            return 1
        attempts = [
            verdict["attempt"]
            for verdict in self._verdicts.values()
            if verdict["claim_id"] == lineage
        ]
        if self.store is not None:
            attempts.extend(
                verdict["attempt"]
                for verdict in self.store.list_documents("verdicts", claim["match_id"])
                if verdict["claim_id"] == lineage
            )
        attempt = max(attempts, default=0) + 1
        if attempt > 10:
            raise RewriteLimitReached(
                f"claim lineage {lineage} already reached attempt 10; a human must review it"
            )
        return attempt

    def _dependency_verified(self, claim_id: str) -> bool:
        verdicts = [v for (cid, _), v in self._verdicts.items() if cid == claim_id]
        if not verdicts and self.store is not None:
            stored = self.store.latest_verdict(claim_id)
            if stored is not None:
                self._verdicts[(stored["claim_id"], stored["attempt"])] = stored
                verdicts = [stored]
        if not verdicts:
            return False
        latest = max(verdicts, key=lambda v: (v["attempt"], v["verdict_id"]))
        return latest["status"] == "verified"

    def _ensure_dependencies(self, claim: Mapping[str, Any], dependency_ids) -> bool:
        """Verify missing dependencies first; False means a check is still pending."""
        for dependency in dependency_ids:
            if self._dependency_verified(dependency):
                continue
            dependency_claim = self.claims.get(dependency)
            if dependency_claim is None:
                continue
            if self.check(dependency_claim) is None:
                return False
        return True

    def _store(self, verdict: dict) -> None:
        self._verdicts[(verdict["claim_id"], verdict["attempt"])] = copy.deepcopy(verdict)
        if self.store is not None:
            self.store.append("verdicts", verdict)
        if self.bus is not None:
            self.bus.publish("verdicts", verdict["match_id"], verdict)


def _verdict_observed(observed: Any) -> Any:
    """Scalar form of a recomputed value for the verdict's ``observed`` field.

    The verdict schema allows only a string, number, boolean or null. A comparison
    or a trend recomputes two numbers; keeping both in one compact string is the
    only representation that neither drops a side nor invents a combined value.
    """
    if isinstance(observed, (list, tuple)):
        values = [
            str(float(value))
            for value in observed
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        ]
        return " vs ".join(values) if values else None
    return observed


def _payload_numbers(events: list[dict]) -> set[float]:
    """Every finite number written in the payloads of the cited evidence events.

    Only explicit ``event`` evidence is passed here: a ``seq_range`` covers many
    events, and authorising all of their payload numbers would open the numeric
    pre-pass far beyond what the rendering cites.
    """
    values: set[float] = set()

    def walk(node: Any) -> None:
        if isinstance(node, Mapping):
            for value in node.values():
                walk(value)
        elif isinstance(node, (list, tuple)):
            for value in node:
                walk(value)
        elif isinstance(node, (int, float)) and not isinstance(node, bool):
            number = float(node)
            if math.isfinite(number):
                values.add(number)

    for event in events:
        walk(event.get("payload", {}))
    return values


def _observed_values(observed: Any) -> set[float]:
    if observed is None or isinstance(observed, bool):
        return set()
    if isinstance(observed, (int, float)):
        return {float(observed)}
    return {
        float(value)
        for value in observed
        if isinstance(value, (int, float)) and not isinstance(value, bool)
    }


_NUMBER_TOKEN = re.compile(
    r"(?P<raw>\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+(?:[.,]\d+)?)(?:\s*(?P<percent>%))?"
)


def _semantic_numbers(text: str) -> tuple[float, ...]:
    """Numeric values in a locale-tolerant, order-independent form.

    Decimal commas, space-grouped thousands and percent-vs-decimal spellings map to
    the same values; narration may reorder numbers, so translations are compared as a
    sorted multiset. Swapping two equal-count numbers is left to the judge meaning check.
    """
    values: list[float] = []
    for match in _NUMBER_TOKEN.finditer(text):
        raw = match.group("raw").replace(" ", "").replace("\u00a0", "").replace("\u202f", "")
        value = float(raw.replace(",", "."))
        if match.group("percent"):
            value /= 100
        values.append(value)
    return tuple(sorted(values))


def _translation_deterministic_failure(english: str, rendering, roster: Roster) -> str | None:
    if _semantic_numbers(english) != _semantic_numbers(rendering["text"]):
        return f"translation {rendering['lang']} changes numbers"
    return roster.translation_name_drift(english, rendering["text"])


def _resolve_failure(claim, events, snapshots, max_seq) -> str | None:
    snapshots_by_id = {snapshot["snapshot_id"]: snapshot for snapshot in snapshots}
    for evidence in claim["evidence"]:
        if evidence["kind"] == "event" and evidence["event_id"] not in events:
            return f"evidence {evidence['event_id']} is not in the stream"
        if evidence["kind"] == "seq_range" and (
            evidence["from_seq"] > evidence["to_seq"] or evidence["to_seq"] > max_seq
        ):
            return "seq_range is invalid"
        if evidence["kind"] == "metric_snapshot":
            snapshot = snapshots_by_id.get(evidence["snapshot_id"])
            if snapshot is None or snapshot["as_of_seq"] != evidence["as_of_seq"]:
                return f"snapshot {evidence['snapshot_id']} is unknown or has the wrong as-of"
    return None


def _future_failure(claim, events, snapshots) -> str | None:
    as_of = claim["as_of_seq"]
    events_by_id = {event["event_id"]: event for event in events}
    for evidence in claim["evidence"]:
        if evidence["kind"] == "event":
            event = events_by_id.get(evidence["event_id"])
            if event and event["seq"] > as_of:
                return f"evidence {event['event_id']} is newer than as_of_seq {as_of}"
        if evidence["kind"] == "seq_range" and evidence["to_seq"] > as_of:
            return f"seq_range ends at {evidence['to_seq']}, newer than as_of_seq {as_of}"
        if evidence["kind"] == "metric_snapshot" and evidence["as_of_seq"] > as_of:
            return f"snapshot is newer than as_of_seq {as_of}"
    as_of_time = max(
        (event["match_time_ms"] for event in events if event["seq"] <= as_of), default=0
    )
    for window in _windows(claim["assertion"]):
        if window["to_ms"] > as_of_time:
            return f"window ends at {window['to_ms']} ms, after as_of_seq"
    return None


def _support_failure(
    claim, events, snapshots_by_id
) -> tuple[str | None, str, bool]:
    assertion = claim["assertion"]
    if assertion["kind"] == "causal_explanation":
        return None, "", False
    if assertion["kind"] != "event_occurred":
        return _metric_support_failure(claim, events, snapshots_by_id)
    candidates = []
    for evidence in claim["evidence"]:
        # role is optional in the contract: absent evidence is not primary (fail closed).
        role = evidence.get("role") or "context"
        if evidence["kind"] == "event":
            event = events.get(evidence.get("event_id"))
            if event:
                candidates.append((event, role))
        elif evidence["kind"] == "seq_range":
            candidates.extend(
                (event, role)
                for event in events.values()
                if evidence["from_seq"] <= event["seq"] <= evidence["to_seq"]
            )
    good = [
        event
        for event, role in candidates
        if role == "primary"
        and event["type"] == assertion["event_type"]
        and assertion["window"]["from_ms"] <= event["match_time_ms"] <= assertion["window"]["to_ms"]
        and _entity_matches(event, assertion.get("subject"))
        and _attributes_match(event, assertion.get("attributes", {}))
    ]
    if good:
        return None, "", True
    right_type = any(event["type"] == assertion["event_type"] for event, _ in candidates)
    wrong_player = any(
        event["type"] == assertion["event_type"]
        and assertion.get("subject", {}).get("entity_type") == "player"
        and event.get("player_id") != assertion["subject"]["entity_id"]
        for event, _ in candidates
    )
    wrong_team = any(
        event["type"] == assertion["event_type"]
        and assertion.get("subject", {}).get("entity_type") == "team"
        and event.get("team_id") != assertion["subject"]["entity_id"]
        for event, _ in candidates
    )
    wrong_time = any(
        event["type"] == assertion["event_type"]
        and not assertion["window"]["from_ms"]
        <= event["match_time_ms"]
        <= assertion["window"]["to_ms"]
        for event, _ in candidates
    )
    wrong_value = any(
        event["type"] == assertion["event_type"]
        and assertion["window"]["from_ms"]
        <= event["match_time_ms"]
        <= assertion["window"]["to_ms"]
        and _entity_matches(event, assertion.get("subject"))
        and not _attributes_match(event, assertion.get("attributes", {}))
        for event, _ in candidates
    )
    context_only = bool(candidates) and all(role == "context" for _, role in candidates)
    code = attribution_code(
        candidates,
        assertion["event_type"],
        event_type_known=right_type,
        wrong_player=wrong_player,
        wrong_team=wrong_team,
        wrong_time=wrong_time,
        wrong_value=wrong_value,
        context_only=context_only,
    )
    if wrong_player:
        return (
            f"evidence shows the wrong player for {assertion.get('subject', {}).get('entity_id')}",
            code,
            True,
        )
    if wrong_time:
        return "evidence is outside the claimed window", code, True
    return "evidence does not support the assertion", code, True


def _metric_support_failure(
    claim, events, snapshots_by_id
) -> tuple[str | None, str, bool]:
    """Check that cited events or snapshots involve every metric subject in a window."""
    assertion = claim["assertion"]
    kind = assertion["kind"]
    metric = assertion["metric"]
    if kind in {"metric_value", "metric_trend"}:
        subjects = [assertion["subject"]]
    else:
        subjects = [assertion["left"], assertion["right"]]
    windows = _windows(assertion)
    cited_events = []
    for evidence in claim["evidence"]:
        if evidence["kind"] == "event" and evidence["event_id"] in events:
            cited_events.append(events[evidence["event_id"]])
        elif evidence["kind"] == "seq_range":
            cited_events.extend(
                event
                for event in events.values()
                if evidence["from_seq"] <= event["seq"] <= evidence["to_seq"]
            )
    cited_snapshots = [
        snapshots_by_id[evidence["snapshot_id"]]
        for evidence in claim["evidence"]
        if evidence["kind"] == "metric_snapshot"
        and evidence["snapshot_id"] in snapshots_by_id
    ]
    for subject in subjects:
        supported = any(
            _entity_matches(event, subject)
            and any(
                window["from_ms"] <= event["match_time_ms"] <= window["to_ms"]
                for window in windows
            )
            for event in cited_events
        )
        if not supported:
            for snapshot in cited_snapshots:
                entity = next(
                    (item for item in snapshot["entities"] if item["subject"] == subject), None
                )
                if (
                    entity is not None
                    and metric in entity["metrics"]
                    and any(snapshot["window"] == window for window in windows)
                ):
                    supported = True
                    break
        if supported:
            continue
        if not cited_events and not cited_snapshots:
            return "no evidence is cited for the metric assertion", "missing_evidence", True
        if cited_snapshots and not any(
            metric in entity["metrics"]
            for snapshot in cited_snapshots
            for entity in snapshot["entities"]
        ):
            return f"cited snapshots do not contain metric {metric}", "evidence_irrelevant", True
        return (
            f"no cited evidence involves {subject['entity_id']} in the claimed window",
            "missing_evidence",
            True,
        )
    return None, "", True


def _windows(assertion):
    if assertion["kind"] == "metric_trend":
        return [assertion["baseline_window"], assertion["comparison_window"]]
    return [assertion["window"]] if "window" in assertion else []
