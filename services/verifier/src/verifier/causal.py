"""Pattern-first causal verification."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

_PATTERNS = ("forced_turnover", "turnover_to_chance", "pass_to_shot")


def registered_pattern_names() -> tuple[str, ...]:
    return _PATTERNS


def _window_of(claim: Mapping[str, Any]) -> dict[str, int]:
    assertion = claim["assertion"]
    if assertion["kind"] == "metric_trend":
        return assertion["comparison_window"]
    return assertion["window"]


def _cited_events(claim: Mapping[str, Any], events: Mapping[str, dict]) -> list[dict]:
    assertion = claim["assertion"]
    subject = assertion.get("subject")
    event_type = assertion.get("event_type")
    result = []
    for evidence in claim["evidence"]:
        if evidence["kind"] == "event":
            event = events.get(evidence["event_id"])
            if (
                event is not None
                and evidence.get("role") == "primary"
                and (event_type is None or event["type"] == event_type)
                and (
                    subject is None
                    or (
                        subject["entity_type"] == "player"
                        and event.get("player_id") == subject["entity_id"]
                    )
                    or (
                        subject["entity_type"] == "team"
                        and event.get("team_id") == subject["entity_id"]
                    )
                )
            ):
                result.append(event)
        elif evidence["kind"] == "seq_range":
            result.extend(
                event
                for event in events.values()
                if evidence["from_seq"] <= event["seq"] <= evidence["to_seq"]
            )
    return sorted(result, key=lambda event: event["seq"])


def pattern_matches(
    cause: Mapping[str, Any],
    effect: Mapping[str, Any],
    events: list[dict],
) -> tuple[str, ...]:
    """Return registered patterns whose endpoints map to the two claims."""
    by_id = {event["event_id"]: event for event in events}
    causes = _cited_events(cause, by_id)
    effects = _cited_events(effect, by_id)
    matches: list[str] = []
    for cause_event in causes:
        for effect_event in effects:
            if cause_event["seq"] >= effect_event["seq"]:
                continue
            delta = effect_event["match_time_ms"] - cause_event["match_time_ms"]
            ctype = cause_event["type"]
            etype = effect_event["type"]
            cpayload = cause_event["payload"]
            epayload = effect_event["payload"]
            if (
                ctype == "pressure"
                and cpayload.get("forced_turnover") is True
                and delta <= 10_000
                and (
                    (etype == "tackle" and epayload.get("outcome") == "won" and delta <= 5_000)
                    or (
                        etype == "possession_change"
                        and cause_event.get("team_id") == effect_event.get("team_id")
                    )
                )
            ):
                matches.append("forced_turnover")
            if (
                ctype == "possession_change"
                and cpayload.get("cause") in {"tackle", "interception"}
                and etype == "shot"
                and cause_event.get("team_id") == effect_event.get("team_id")
                and delta <= 20_000
                and not _possession_changed_between(events, cause_event["seq"], effect_event["seq"])
            ):
                matches.append("turnover_to_chance")
            if (
                ctype == "pass"
                and etype == "shot"
                and epayload.get("assist_event_id") == cause_event["event_id"]
                and delta <= 8_000
                and not _possession_changed_between(events, cause_event["seq"], effect_event["seq"])
            ):
                matches.append("pass_to_shot")
    return tuple(dict.fromkeys(matches))


def _possession_changed_between(events: list[dict], from_seq: int, to_seq: int) -> bool:
    """A second possession change means the pattern's spell ended."""
    return any(
        event["type"] == "possession_change" and from_seq < event["seq"] < to_seq
        for event in events
    )


def precedence(cause: Mapping[str, Any], effect: Mapping[str, Any]) -> bool:
    return _window_of(cause)["to_ms"] <= _window_of(effect)["to_ms"]
