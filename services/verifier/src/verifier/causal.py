"""Pattern-first causal verification."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

_PATTERNS = ("forced_turnover", "turnover_to_chance", "pass_to_shot")


def registered_pattern_names() -> tuple[str, ...]:
    return _PATTERNS


def _window_of(claim: Mapping[str, Any]) -> dict[str, int] | None:
    """The match-clock window of a claim, or None for kinds without one (causal)."""
    assertion = claim["assertion"]
    if assertion["kind"] == "metric_trend":
        return assertion["comparison_window"]
    return assertion.get("window")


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
                and cause_event.get("team_id") == effect_event.get("team_id")
                and isinstance(cpayload.get("distance_m"), (int, float))
                and cpayload["distance_m"] <= 10
                and delta <= 5_000
                and (
                    (etype == "tackle" and epayload.get("outcome") == "won")
                    or etype == "possession_change"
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
    """Cause window ends no later than the effect window.

    Claims without windows (a causal claim cited as a dependency) cannot be
    ordered by match clock; their verified-dependency requirement still applies.
    """
    cause_window = _window_of(cause)
    effect_window = _window_of(effect)
    if cause_window is None or effect_window is None:
        return True
    return cause_window["to_ms"] <= effect_window["to_ms"]
