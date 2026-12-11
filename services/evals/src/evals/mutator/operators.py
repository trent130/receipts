"""Fifteen one-change corruption operators, each returning a schema-valid claim."""

from __future__ import annotations

import copy
import random
import re
from collections.abc import Callable

import validate as contracts

from .context import EvalContext


class Skip(Exception):
    """Explicit, non-emitting result for an operator that cannot apply."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


Mutation = tuple[dict, str]
Operator = Callable[[dict, EvalContext, random.Random], Mutation | Skip]


def _claim_id(claim: dict) -> str:
    value = int(claim["claim_id"].removeprefix("cl_")) + 1_000_000
    return f"cl_{value:07d}"


def _derive(claim: dict) -> dict:
    changed = copy.deepcopy(claim)
    changed["claim_id"] = _claim_id(claim)
    changed.pop("supersedes", None)
    changed["produced_by"] = {
        "agent": "narrator",
        "run_id": "run_mutator01",
        "agent_version": "0.1.0",
    }
    return changed


def _require_subject(claim: dict) -> dict:
    subject = claim["assertion"].get("subject")
    if subject is None:
        raise Skip("assertion has no subject")
    return subject


def _replace_token(text: str, old: str, new: str) -> str:
    if not old or old not in text:
        return text
    return text.replace(old, new)


def _semantic_payload(claim: dict) -> dict:
    """The claim's meaning. Ids and authorship are mutation bookkeeping."""
    value = copy.deepcopy(claim)
    for key in ("claim_id", "produced_by", "supersedes"):
        value.pop(key, None)
    return value


def _window_of(assertion: dict) -> dict | None:
    if assertion["kind"] == "metric_trend":
        return assertion.get("comparison_window")
    return assertion.get("window")


def _swap_entity(
    claim: dict, context: EvalContext, rng: random.Random, entity_type: str
) -> Mutation:
    subject = _require_subject(claim)
    if subject["entity_type"] != entity_type:
        raise Skip(f"subject is not a {entity_type}")
    if entity_type == "player":
        old = context.player(subject["entity_id"])
        candidates = (
            [
                item
                for item in context.players
                if item["player_id"] != subject["entity_id"] and item["team_id"] == old["team_id"]
            ]
            if old
            else []
        )
        if not candidates:
            raise Skip("no alternate player is available")
        replacement = rng.choice(candidates)
        old_label, new_label = f"No. {old['shirt_number']}", f"No. {replacement['shirt_number']}"
    else:
        old = context.team(subject["entity_id"])
        candidates = [item for item in context.teams if item["team_id"] != subject["entity_id"]]
        if not candidates or old is None:
            raise Skip("no alternate team is available")
        replacement = rng.choice(candidates)
        old_label, new_label = old["name"], replacement["name"]
    changed = _derive(claim)
    changed["assertion"]["subject"]["entity_id"] = (
        replacement["player_id"] if entity_type == "player" else replacement["team_id"]
    )
    for rendering in changed["renderings"]:
        rendering["text"] = _replace_token(rendering["text"], old_label, new_label)
    detail = f"{old_label} -> {new_label}; evidence is unchanged"
    return changed, detail[:200]


def swap_player(claim: dict, context: EvalContext, rng: random.Random) -> Mutation | Skip:
    return _swap_entity(claim, context, rng, "player")


def swap_team(claim: dict, context: EvalContext, rng: random.Random) -> Mutation | Skip:
    return _swap_entity(claim, context, rng, "team")


def shift_window(claim: dict, context: EvalContext, rng: random.Random) -> Mutation | Skip:
    assertion = claim["assertion"]
    window = assertion.get("window")
    if window is None:
        raise Skip("assertion has no window")
    if claim["as_of_seq"] > len(context.events):
        raise Skip("as_of_seq is beyond the stream")
    as_of_time = context.events[claim["as_of_seq"] - 1]["match_time_ms"]
    evidence = [
        context.event_by_id(item["event_id"])
        for item in claim["evidence"]
        if item["kind"] == "event"
    ]
    start = min((item["match_time_ms"] for item in evidence if item), default=window["from_ms"])
    duration = window["to_ms"] - window["from_ms"]
    if duration < 1:
        raise Skip("window has no duration")
    limit = as_of_time - duration
    if limit < 0:
        raise Skip("window cannot fit before the as-of event")
    shifted_to = min(max(0, start - duration - rng.randint(1, 5_000)), limit)
    if shifted_to == window["from_ms"]:
        if window["from_ms"] + 1 > limit:
            raise Skip("cannot shift the window without crossing the as-of event")
        shifted_to = window["from_ms"] + 1
    changed = _derive(claim)
    changed["assertion"]["window"] = {"from_ms": shifted_to, "to_ms": shifted_to + duration}
    detail = f"window {window['from_ms']}-{window['to_ms']} -> {shifted_to}-{shifted_to + duration}"
    return changed, detail[:200]


def perturb_value(claim: dict, context: EvalContext, rng: random.Random) -> Mutation | Skip:
    assertion = claim["assertion"]
    if assertion["kind"] not in {"metric_value"} or "value" not in assertion:
        raise Skip("assertion is not a numeric metric value")
    changed = _derive(claim)
    old = assertion["value"]
    tolerance = assertion.get("tolerance", 0.0)
    delta = max(0.01, tolerance * 4 + rng.choice([0.01, 0.02, 0.05]))
    new = round(old + delta, 4)
    changed["assertion"]["value"] = new
    for rendering in changed["renderings"]:
        rendering["text"] = _replace_token(rendering["text"], f"{old:g}", f"{new:g}")
    return changed, f"value {old:g} -> {new:g} outside tolerance {tolerance:g}"[:200]


def flip_comparison(claim: dict, context: EvalContext, rng: random.Random) -> Mutation | Skip:
    assertion = claim["assertion"]
    if assertion["kind"] != "metric_comparison":
        raise Skip("assertion is not a comparison")
    changed = _derive(claim)
    relation = assertion["relation"]
    inverse = {"greater": "less", "less": "greater", "roughly_equal": "greater"}[relation]
    changed["assertion"]["relation"] = inverse
    words = {
        "greater": ("greater", "less"),
        "less": ("less", "greater"),
        "roughly_equal": ("roughly equal", "greater"),
    }
    old_word, new_word = words[relation]
    for rendering in changed["renderings"]:
        rendering["text"] = _replace_token(rendering["text"], old_word, new_word)
    return changed, f"comparison {relation} -> {inverse}"[:200]


def flip_trend(claim: dict, context: EvalContext, rng: random.Random) -> Mutation | Skip:
    assertion = claim["assertion"]
    if assertion["kind"] != "metric_trend":
        raise Skip("assertion is not a trend")
    changed = _derive(claim)
    direction = assertion["direction"]
    new_direction = {"increase": "decrease", "decrease": "increase", "stable": "increase"}[
        direction
    ]
    changed["assertion"]["direction"] = new_direction
    words = {
        "increase": ("increased", "decreased"),
        "decrease": ("decreased", "increased"),
        "stable": ("stable", "increased"),
    }
    old_word, new_word = words[direction]
    for rendering in changed["renderings"]:
        rendering["text"] = _replace_token(rendering["text"], old_word, new_word)
    return changed, f"trend {direction} -> {new_direction}"[:200]


def drop_primary_evidence(claim: dict, context: EvalContext, rng: random.Random) -> Mutation | Skip:
    primary = [item for item in claim["evidence"] if item.get("role") == "primary"]
    contextual = [item for item in claim["evidence"] if item.get("role") != "primary"]
    if len(primary) != 1 or not contextual:
        raise Skip(
            "operator needs exactly one primary reference and at least one context reference"
        )
    changed = _derive(claim)
    changed["evidence"] = copy.deepcopy(contextual)
    return changed, f"dropped primary evidence {primary[0]}"[:200]


def redirect_evidence(claim: dict, context: EvalContext, rng: random.Random) -> Mutation | Skip:
    index = next(
        (i for i, item in enumerate(claim["evidence"]) if item.get("role") == "primary"),
        None,
    )
    if index is None:
        raise Skip("operator needs a primary reference")
    primary = claim["evidence"][index]
    if primary["kind"] != "event":
        raise Skip("operator needs a primary event reference")
    original = context.event_by_id(primary["event_id"])
    assertion = claim["assertion"]
    cited = {item.get("event_id") for item in claim["evidence"]}
    candidates = [
        event
        for event in context.events
        if event.get("type")
        not in {"match_metadata", "period_start", "period_end", "tracking_frame"}
        and event["event_id"] != primary["event_id"]
        and event["event_id"] not in cited
        and event["seq"] <= claim["as_of_seq"]
        and (
            event.get("type") != assertion.get("event_type")
            or event.get("team_id") != assertion.get("subject", {}).get("entity_id")
        )
    ]
    if original is None or not candidates:
        raise Skip("no real event of another type or subject is available")
    replacement = rng.choice(candidates)
    changed = _derive(claim)
    changed["evidence"] = copy.deepcopy(claim["evidence"])
    changed["evidence"][index] = {
        "kind": "event",
        "event_id": replacement["event_id"],
        "role": "primary",
    }
    return changed, f"primary evidence {original['event_id']} -> {replacement['event_id']}"[:200]


def fabricate_evidence_id(claim: dict, context: EvalContext, rng: random.Random) -> Mutation | Skip:
    used = {item.get("event_id") for item in claim["evidence"]} | {
        event["event_id"] for event in context.events
    }
    number = 9_999_999
    while f"ev_{number:07d}" in used:
        number -= 1
        if number <= 0:
            raise Skip("no unused fabricated event id is available")
    fabricated = f"ev_{number:07d}"
    changed = _derive(claim)
    if changed["evidence"]:
        changed["evidence"][0] = {
            "kind": "event",
            "event_id": fabricated,
            "role": "primary",
        }
    else:
        changed["evidence"] = [{"kind": "event", "event_id": fabricated, "role": "primary"}]
        changed["depends_on"] = []
        changed["assertion"] = {
            "kind": "event_occurred",
            "event_type": "shot",
            "subject": {"entity_type": "team", "entity_id": context.teams[0]["team_id"]},
            "window": {"from_ms": 0, "to_ms": 1},
        }
    return changed, f"cited {fabricated} outside the stream"[:200]


def cite_future_event(claim: dict, context: EvalContext, rng: random.Random) -> Mutation | Skip:
    future = next(
        (
            event
            for event in context.events
            if event["seq"] > claim["as_of_seq"]
            and event["type"] not in {"tracking_frame", "period_end"}
        ),
        None,
    )
    if future is None:
        raise Skip("no future event is available")
    changed = _derive(claim)
    changed["evidence"] = copy.deepcopy(claim["evidence"])
    changed["evidence"].append({"kind": "event", "event_id": future["event_id"], "role": "context"})
    return changed, f"added future {future['event_id']} at seq {future['seq']}"[:200]


def invent_causal_link(claim: dict, context: EvalContext, rng: random.Random) -> Mutation | Skip:
    candidates = [
        sibling
        for sibling in context.siblings
        if sibling["match_id"] == claim["match_id"]
        and sibling["claim_id"] not in claim["depends_on"]
        and sibling["claim_id"] != claim["claim_id"]
        and _window_of(sibling["assertion"]) is not None
    ]
    if len(candidates) < 2:
        raise Skip("need two windowed claims for an invented link")
    first, second = rng.sample(candidates, 2)
    cause, effect = sorted((first, second), key=lambda item: _window_of(item["assertion"])["to_ms"])
    changed = _derive(claim)
    changed["assertion"] = {
        "kind": "causal_explanation",
        "cause_claim_id": cause["claim_id"],
        "effect_claim_id": effect["claim_id"],
        "mechanism": "The first moment directly caused the second.",
    }
    changed["evidence"] = []
    changed["depends_on"] = [cause["claim_id"], effect["claim_id"]]
    changed["as_of_seq"] = max(changed["as_of_seq"], cause["as_of_seq"], effect["as_of_seq"])
    changed["renderings"] = [
        {
            "lang": "en",
            "text": "The first moment is why the second happened.",
            "origin": "authored",
            "human_reviewed": False,
        }
    ]
    return changed, f"linked {cause['claim_id']} -> {effect['claim_id']} without support"[:200]


def reverse_causal_order(claim: dict, context: EvalContext, rng: random.Random) -> Mutation | Skip:
    assertion = claim["assertion"]
    if assertion["kind"] != "causal_explanation":
        raise Skip("assertion is not causal")
    changed = _derive(claim)
    cause, effect = assertion["cause_claim_id"], assertion["effect_claim_id"]
    changed["assertion"]["cause_claim_id"], changed["assertion"]["effect_claim_id"] = effect, cause
    changed["depends_on"] = [effect, cause]
    changed["assertion"]["mechanism"] = "The later moment caused the earlier moment."
    for rendering in changed["renderings"]:
        rendering["text"] = "The later moment is why the earlier moment happened."
    return changed, f"swapped cause {cause} and effect {effect}"[:200]


def embellish_rendering(claim: dict, context: EvalContext, rng: random.Random) -> Mutation | Skip:
    rendering = next((item for item in claim["renderings"] if item["lang"] == "en"), None)
    if rendering is None:
        raise Skip("claim has no English rendering")
    changed = _derive(claim)
    target = next(item for item in changed["renderings"] if item["lang"] == "en")
    text = target["text"]
    candidate = (text.rstrip(".") + ", the best of the match.")[:400]
    if candidate == text:
        candidate = ("Arguably, " + text)[:400]
    if candidate == text:
        raise Skip("cannot embellish a 400-character rendering")
    target["text"] = candidate
    return changed, "added an unsupported superlative to the English rendering"[:200]


def contradict_rendering(claim: dict, context: EvalContext, rng: random.Random) -> Mutation | Skip:
    rendering = next((item for item in claim["renderings"] if item["lang"] == "en"), None)
    if rendering is None:
        raise Skip("claim has no English rendering")
    text = rendering["text"]
    pairs = [
        ("increase", "decrease"),
        ("increased", "decreased"),
        ("greater", "less"),
        ("won", "lost"),
        ("led", "trailed"),
        ("forced", "failed to force"),
    ]
    replacement = next(((old, new) for old, new in pairs if old in text), None)
    changed = _derive(claim)
    target = next(item for item in changed["renderings"] if item["lang"] == "en")
    if replacement is not None:
        target["text"] = _replace_token(text, *replacement)[:400]
    if replacement is None or target["text"] == text:
        target["text"] = ("Despite the evidence, " + text)[:400]
    if target["text"] == text:
        raise Skip("cannot contradict the English rendering")
    return changed, "negated or reversed a direction word in English rendering"[:200]


def drift_translation(claim: dict, context: EvalContext, rng: random.Random) -> Mutation | Skip:
    translated = next((item for item in claim["renderings"] if item["lang"] != "en"), None)
    if translated is None:
        raise Skip("claim has no translated rendering")
    changed = _derive(claim)
    target = next(item for item in changed["renderings"] if item["lang"] == translated["lang"])
    match = re.search(r"\d+(?:\.\d+)?", target["text"])
    if match:
        value = match.group(0)
        replacement = value[::-1] if value != value[::-1] else ("1" if value != "1" else "2")
    else:
        replacement = ""
        value = ""
    if replacement:
        target["text"] = target["text"].replace(value, replacement, 1)
    else:
        target["text"] = ("Kwa bahati mbaya: " + target["text"])[:400]
    if target["text"] == translated["text"]:
        raise Skip("cannot drift the translated rendering")
    return changed, f"changed translated {target['lang']} numeral {value or 'wording'}"[:200]


OPERATORS: dict[str, Operator] = {
    "swap_player": swap_player,
    "swap_team": swap_team,
    "shift_window": shift_window,
    "perturb_value": perturb_value,
    "flip_comparison": flip_comparison,
    "flip_trend": flip_trend,
    "drop_primary_evidence": drop_primary_evidence,
    "redirect_evidence": redirect_evidence,
    "fabricate_evidence_id": fabricate_evidence_id,
    "cite_future_event": cite_future_event,
    "invent_causal_link": invent_causal_link,
    "reverse_causal_order": reverse_causal_order,
    "embellish_rendering": embellish_rendering,
    "contradict_rendering": contradict_rendering,
    "drift_translation": drift_translation,
}


def apply_operator(
    operator: str, claim: dict, context: EvalContext, rng: random.Random
) -> Mutation | Skip:
    function = OPERATORS.get(operator)
    if function is None:
        raise ValueError(f"unknown corruption operator {operator!r}")
    try:
        result = function(claim, context, rng)
    except Skip as skip:
        return skip
    if isinstance(result, Skip):
        return result
    changed, detail = result
    errors = contracts.validate_claim(changed)
    if errors:
        raise ValueError(f"{operator} produced an invalid claim: {errors[0]}")
    if _semantic_payload(changed) == _semantic_payload(claim):
        raise ValueError(f"{operator} emitted a semantic no-op")
    return changed, detail
