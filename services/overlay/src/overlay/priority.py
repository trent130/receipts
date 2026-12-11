"""Deterministic personalization priority rules.

``priority = min(100, round(100 * max salience of cited claims) + boosts)``.
Boosts: +15 when a cited subject is the favorite team, a favorite player or the
focus player (at most once), +10 when the focus metric is the cited metric.
Overlays with no claims take a per-kind base priority from configuration.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from .config import OverlayConfig


def _subjects(claim: Mapping[str, Any], claims: Mapping[str, Mapping]) -> list[dict]:
    assertion = claim["assertion"]
    result = []
    if "subject" in assertion:
        result.append(assertion["subject"])
    if "left" in assertion:
        result.extend([assertion["left"], assertion["right"]])
    for dependency in claim.get("depends_on", []):
        dependency_claim = claims.get(dependency)
        if dependency_claim and "subject" in dependency_claim["assertion"]:
            result.append(dependency_claim["assertion"]["subject"])
    return result


def boost_for_claim(
    claim: Mapping[str, Any],
    profile: Mapping[str, Any],
    claims: Mapping[str, Mapping],
    events: Mapping[str, Mapping] | None = None,
) -> int:
    subjects = _subjects(claim, claims)
    team_ids = {
        subject["entity_id"] for subject in subjects if subject.get("entity_type") == "team"
    }
    player_ids = {
        subject["entity_id"] for subject in subjects if subject.get("entity_type") == "player"
    }
    focus = profile.get("focus", {})
    boost = 0
    if (
        team_ids & set(profile.get("favorite_team_ids", []))
        or player_ids & set(profile.get("favorite_player_ids", []))
        or (focus.get("kind") == "player" and focus.get("player_id") in player_ids)
    ):
        boost += 15
    if focus.get("kind") == "metric" and claim["assertion"].get("metric") == focus.get("metric"):
        boost += 10
    return boost


def priority_for_claims(
    claim_ids: Iterable[str],
    claims: Mapping[str, Mapping],
    profile: Mapping[str, Any],
    events: Mapping[str, Mapping] | None = None,
) -> int:
    cited = [claims[claim_id] for claim_id in claim_ids if claim_id in claims]
    if not cited:
        return 0
    salience = max(claim["salience"] for claim in cited)
    boost = max(boost_for_claim(claim, profile, claims, events) for claim in cited)
    return min(100, round(salience * 100) + boost)


def priority_for_claim(
    claim: Mapping[str, Any],
    profile: Mapping[str, Any],
    claims: Mapping[str, Mapping],
    events: Mapping[str, Mapping] | None = None,
) -> int:
    return priority_for_claims([claim["claim_id"]], claims, profile, events)


def priority_for_source(
    kind: str,
    profile: Mapping[str, Any],
    config: OverlayConfig | None = None,
    *,
    metric: str | None = None,
) -> int:
    resolved = config or OverlayConfig()
    base = resolved.base_priority_for(kind)
    focus = profile.get("focus", {})
    if focus.get("kind") == "metric" and focus.get("metric") == metric:
        base += 10
    return min(100, base)
