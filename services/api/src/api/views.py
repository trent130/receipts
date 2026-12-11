"""Fail-closed read views over the fixture world.

Every view enforces the same policy before returning a document:

* only a *verified latest* verdict makes a claim usable;
* dropped overlays are never served;
* a shown overlay never cites a superseded claim;
* every projected document is re-validated against the contracts;
* non-English text that a human has not reviewed is dropped in demo mode and
  flagged otherwise.
"""

from __future__ import annotations

import copy

import validate as contracts

from .fixtures import FixtureWorld

SHOWN_DISPOSITIONS = ("scheduled", "preempted")
TEXT_KINDS = ("lower_third", "stat_card")
HUD_STAGES = ("interpret", "explain", "verify", "render")


def _percentile_rank(pct: float, count: int) -> int:
    """Nearest-rank with half-up rounding; mirrored by apps/web/src/lib/selectors.ts."""
    if count <= 0:
        return 0
    return max(0, min(count - 1, int((pct / 100.0) * (count - 1) + 0.5)))


class ProjectionError(RuntimeError):
    """A view would have served a document that violates the contracts."""


def profile_or_error(profiles: list[dict], profile_id: str | None) -> dict:
    if profile_id is None:
        return profiles[0]
    for profile in profiles:
        if profile["profile_id"] == profile_id:
            return profile
    raise KeyError(profile_id)


def _rendering(claim: dict, lang: str) -> dict | None:
    return next((r for r in claim["renderings"] if r["lang"] == lang), None)


def _reviewed(world: FixtureWorld, claim_ids: list[str], lang: str) -> bool:
    if not claim_ids:
        return True
    for claim_id in claim_ids:
        claim = world.claim(claim_id)
        rendering = _rendering(claim, lang) if claim else None
        if rendering is None or not rendering["human_reviewed"]:
            return False
    return True


def _project_overlay(
    world: FixtureWorld, overlay: dict, profile: dict, demo_mode: bool
) -> dict | None:
    """Project one overlay onto a profile without ever re-deriving its numbers."""
    lang = profile["lang"]
    if overlay["priority"] < contracts.DENSITY_MIN_PRIORITY[profile["density"]]:
        return None
    claim_ids = list(overlay["source"]["claim_ids"])
    if not all(world.is_verified(cid) for cid in claim_ids):
        return None
    if any(cid in world.superseded_ids() for cid in claim_ids):
        return None

    projected = copy.deepcopy(overlay)
    projected["profile_id"] = profile["profile_id"]
    if overlay["kind"] == "lower_third":
        claim = world.claim(claim_ids[0])
        rendering = _rendering(claim, lang) if claim else None
        if rendering is None:
            return None
        projected["lang"] = lang
        projected["payload"]["text"] = rendering["text"]
    else:
        projected["lang"] = lang

    reviewed = _reviewed(world, claim_ids, lang)
    if demo_mode and lang != "en" and not reviewed:
        return None
    errors = contracts.validate_overlay(projected)
    if errors:
        raise ProjectionError(f"projected overlay {overlay['overlay_id']} is invalid: {errors[0]}")
    return {
        "overlay": projected,
        "human_reviewed": reviewed,
        "start_ms": projected["timing"]["start_ms"],
        "end_ms": _end_ms(projected, world.overlays),
    }


def _end_ms(overlay: dict, all_overlays: list[dict]) -> int:
    end = overlay["timing"]["start_ms"] + overlay["timing"]["duration_ms"]
    if overlay["disposition"] == "preempted" and overlay.get("displaced_by"):
        displacer = next(
            (o for o in all_overlays if o["overlay_id"] == overlay["displaced_by"]), None
        )
        if displacer is not None:
            end = min(end, displacer["timing"]["start_ms"])
    return end


def overlay_view(
    world: FixtureWorld, profiles: list[dict], profile_id: str | None, demo_mode: bool
) -> list[dict]:
    """Ordered, renderable overlay envelopes for one profile."""
    profile = profile_or_error(profiles, profile_id)
    kept: list[dict] = []
    for overlay in world.overlays:
        if overlay["disposition"] not in SHOWN_DISPOSITIONS:
            continue
        item = _project_overlay(world, overlay, profile, demo_mode)
        if item is not None:
            kept.append(item)
    # A preempted overlay whose displacer was filtered out would be invalid.
    ids = {item["overlay"]["overlay_id"] for item in kept}
    kept = [
        item
        for item in kept
        if item["overlay"]["disposition"] != "preempted" or item["overlay"]["displaced_by"] in ids
    ]
    kept.sort(key=lambda item: (item["start_ms"], item["overlay"]["overlay_id"]))

    errors = contracts.check_overlays(
        [item["overlay"] for item in kept],
        world.claims,
        world.events,
        world.verdicts,
        require_reviewed=False,
        snapshots=world.snapshots,
        profiles=profiles,
    )
    if errors:
        raise ProjectionError(
            f"overlay projection for {profile['profile_id']} is invalid: {errors[0]}"
        )
    return kept


def state_view(world: FixtureWorld) -> dict:
    """Match state with key moments restricted to verified claims."""
    state = copy.deepcopy(world.match_state)
    state["key_moments"] = [
        moment for moment in state["key_moments"] if world.is_verified(moment["claim_id"])
    ]
    for rank, moment in enumerate(state["key_moments"], start=1):
        moment["rank"] = rank
    errors = contracts.validate_match_state(state)
    if errors:
        raise ProjectionError(f"match state is invalid: {errors[0]}")
    return state


def recap_view(
    world: FixtureWorld,
    profiles: list[dict],
    profile_id: str | None,
    demo_mode: bool,
    kind: str | None = None,
) -> dict:
    """Recap projected onto a profile from the cited claims' renderings only."""
    profile = profile_or_error(profiles, profile_id)
    basis = world.recap
    if kind is not None and basis["kind"] != kind:
        raise KeyError(kind)
    recap = copy.deepcopy(basis)
    recap["lang"] = profile["lang"]
    recap["profile_id"] = profile["profile_id"]
    sections = []
    for section in recap["sections"]:
        claim_ids = section["claim_ids"]
        if not all(world.is_verified(cid) for cid in claim_ids):
            continue
        if any(cid in world.superseded_ids() for cid in claim_ids):
            continue
        texts = []
        reviewed = True
        for claim_id in claim_ids:
            claim = world.claim(claim_id)
            rendering = _rendering(claim, profile["lang"]) if claim else None
            if rendering is None:
                texts = []
                break
            reviewed = reviewed and rendering["human_reviewed"]
            texts.append(rendering["text"])
        if not texts:
            continue
        if demo_mode and profile["lang"] != "en" and not reviewed:
            continue
        sections.append({**section, "text": " ".join(texts)})
    recap["sections"] = sections
    if not sections:
        raise LookupError("no verified recap sections for this profile")
    errors = contracts.validate_recap(recap)
    if errors:
        raise ProjectionError(f"recap projection is invalid: {errors[0]}")
    errors = contracts.check_recap(
        recap,
        world.claims,
        world.verdicts,
        world.events,
        state=state_view(world),
        profiles=profiles,
        require_reviewed=False,
    )
    if errors:
        raise ProjectionError(f"recap projection is invalid: {errors[0]}")
    return recap


def claim_detail(world: FixtureWorld, claim_id: str) -> dict | None:
    """Everything the evidence panel shows for one claim, fail-closed flags included."""
    claim = world.claim(claim_id)
    if claim is None:
        return None
    latest = world.latest_verdict(claim_id)
    verified = latest is not None and latest["status"] == "verified"

    recomputed: float | None = None
    if verified and claim["assertion"]["kind"] == "metric_value":
        check = next((c for c in latest["checks"] if c["check"] == "assertion_numeric_match"), None)
        if check is not None and isinstance(check.get("observed"), (int, float)):
            recomputed = check["observed"]

    superseded_by = [c["claim_id"] for c in world.claims if c.get("supersedes") == claim_id]
    lineage_ids = list(claim.get("depends_on", []))
    if claim.get("supersedes"):
        lineage_ids.append(claim["supersedes"])
    lineage_ids.extend(superseded_by)
    lineage = []
    for other_id in dict.fromkeys(lineage_ids):
        other = world.claim(other_id)
        if other is not None:
            lineage.append(
                {
                    "claim_id": other_id,
                    "relation": (
                        "supersedes"
                        if other_id == claim.get("supersedes")
                        else "superseded_by"
                        if other_id in superseded_by
                        else "depends_on"
                    ),
                    "claim": other,
                    "verified": world.is_verified(other_id),
                }
            )

    return {
        "claim": claim,
        "latest_verdict": latest,
        "verdict_history": world.verdicts_for(claim_id),
        "verifier_version": latest["verifier"]["version"] if latest else None,
        "recomputed_value": recomputed,
        "verified": verified,
        "usable": verified and claim_id not in world.superseded_ids(),
        "lineage": lineage,
    }


def latency_stats(envelopes: list[dict]) -> dict:
    """Event-to-overlay latency percentiles and per-stage breakdown."""
    from datetime import datetime

    def ms(value: str) -> float:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() * 1000.0

    totals: list[float] = []
    stages: dict[str, list[float]] = {stage: [] for stage in HUD_STAGES}
    last: float | None = None
    for item in envelopes:
        latency = item["overlay"].get("latency")
        if not latency:
            continue
        total = ms(latency["compiled_at"]) - ms(latency["event_emitted_at"])
        totals.append(total)
        for stage in HUD_STAGES:
            stages[stage].append(float(latency["stages_ms"][stage]))
        last = total

    def percentile(values: list[float], pct: float) -> float | None:
        if not values:
            return None
        ordered = sorted(values)
        rank = _percentile_rank(pct, len(ordered))
        return round(ordered[rank], 2)

    return {
        "count": len(totals),
        "p50_ms": percentile(totals, 50),
        "p95_ms": percentile(totals, 95),
        "last_ms": round(last, 2) if last is not None else None,
        "stages_p50_ms": {stage: percentile(stages[stage], 50) for stage in HUD_STAGES},
    }


def counters(world: FixtureWorld, envelopes: list[dict]) -> dict:
    """Transparency counters; unverified_shown is the number that must stay zero."""
    latest = {cid: world.latest_verdict(cid) for cid in {c["claim_id"] for c in world.claims}}
    shown: set[str] = set()
    for item in envelopes:
        overlay = item["overlay"]
        shown.update(overlay["source"]["claim_ids"])
        for metric in (
            overlay["payload"].get("metrics", []) if overlay["kind"] == "stat_card" else []
        ):
            shown.add(metric["claim_id"])
    unverified_shown = [cid for cid in shown if not world.is_verified(cid)]
    return {
        "claims_verified": sum(1 for v in latest.values() if v and v["status"] == "verified"),
        "claims_rejected": sum(1 for v in latest.values() if v and v["status"] == "rejected"),
        "claims_rewritten": sum(1 for c in world.claims if "supersedes" in c),
        "claims_shown": len(shown),
        "overlays_shown": len(envelopes),
        "unverified_shown": len(unverified_shown),
        "unverified_shown_claim_ids": sorted(unverified_shown),
    }


def hud_view(
    world: FixtureWorld, profiles: list[dict], profile_id: str | None, demo_mode: bool
) -> dict:
    envelopes = overlay_view(world, profiles, profile_id, demo_mode)
    return {"counters": counters(world, envelopes), "latency": latency_stats(envelopes)}
