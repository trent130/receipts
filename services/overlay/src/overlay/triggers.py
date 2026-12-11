"""Build overlay candidates from validated source documents.

A candidate is everything the resolver needs to decide a slot: kind, profile,
trigger event, earliest start, priority, payload and whether the cited claims
are eligible. Compilation into a contract document happens in ``compile``.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

import validate as contracts

from .config import OverlayConfig
from .models import OverlayCandidate
from .priority import priority_for_claim, priority_for_source

INDEX_METRICS = ("control_index", "pressure_index", "rhythm_index")
SNAPSHOT_METRIC_TO_INDICATOR = {"top_speed_kmh": "speed_kmh", "distance_km": "distance_km"}
ID_SPACE = 10_000_000


def overlay_id_for(key: tuple) -> str:
    """Deterministic numeric id from an overlay's content identity.

    Sequential counters shift when a later batch inserts a candidate earlier in the
    order; a content id stays the same, so an incremental runner can recompile the
    full stream without ever reusing an id or breaking a ``displaced_by`` reference.
    """
    digest = hashlib.sha256(repr(key).encode("utf-8")).hexdigest()
    return f"ov_{int(digest[:16], 16) % ID_SPACE:07d}"



@dataclass(frozen=True, slots=True)
class ThresholdNotice:
    event_seq: int
    match_time_ms: int
    player_id: str
    metric: str
    snapshot_metric: str
    threshold: float
    observed: float
    snapshot_id: str
    match_id: str


@dataclass(slots=True)
class CandidateResult:
    candidates: list[OverlayCandidate] = field(default_factory=list)
    review_omitted: int = 0
    density_omitted: int = 0


def _latest_verdicts(verdicts: list[dict]) -> dict[str, dict]:
    latest: dict[str, dict] = {}
    for verdict in verdicts:
        current = latest.get(verdict["claim_id"])
        if current is None or (verdict["attempt"], verdict["verdict_id"]) > (
            current["attempt"],
            current["verdict_id"],
        ):
            latest[verdict["claim_id"]] = verdict
    return latest


def _superseded_ids(claims: list[dict]) -> set[str]:
    return {claim["supersedes"] for claim in claims if "supersedes" in claim}


def kicker_for(claim: dict) -> str:
    """Map a claim to the lower-third kicker required by the spec."""
    assertion = claim["assertion"]
    if assertion["kind"] == "causal_explanation":
        return "why_it_matters"
    if claim["produced_by"]["agent"] == "recap_editor" or assertion["kind"] == "metric_trend":
        return "recap"
    return "key_moment"


def _highlight_players(
    claim: dict, claims_by_id: dict[str, dict], events_by_id: dict[str, dict]
) -> list[str]:
    highlights: list[str] = []
    subject = claim["assertion"].get("subject")
    if subject and subject["entity_type"] == "player":
        highlights.append(subject["entity_id"])
    for dependency in claim.get("depends_on", []):
        dependency_claim = claims_by_id.get(dependency)
        if dependency_claim is None:
            continue
        player = dependency_claim["assertion"].get("subject")
        if player and player["entity_type"] == "player":
            highlights.append(player["entity_id"])
        for evidence in dependency_claim.get("evidence", []):
            event_id = evidence.get("event_id")
            if not event_id:
                continue
            related = events_by_id.get(event_id)
            target = related.get("payload", {}).get("target_player_id") if related else None
            if target:
                highlights.append(target)
    return list(dict.fromkeys(highlights))[:3]


def _stat_snapshot(
    snapshots: list[dict], subject: dict, metric: str, trigger_seq: int
) -> dict | None:
    """Newest snapshot at or before the trigger that carries the metric (as-of discipline)."""
    usable = [
        snapshot
        for snapshot in snapshots
        if snapshot["as_of_seq"] <= trigger_seq
        and any(
            entity["subject"] == subject and metric in entity["metrics"]
            for entity in snapshot["entities"]
        )
    ]
    return max(usable, key=lambda item: (item["as_of_seq"], item["snapshot_id"]), default=None)


def _momentum_snapshot(snapshots: list[dict]) -> dict | None:
    """Latest snapshot that is a pure two-team index reading."""
    chosen = None
    for snapshot in snapshots:
        entities = snapshot["entities"]
        if len(entities) != 2 or not all(
            entity["subject"]["entity_type"] == "team" for entity in entities
        ):
            continue
        metric_sets = {frozenset(entity["metrics"]) for entity in entities}
        if len(metric_sets) != 1:
            continue
        (metrics,) = metric_sets
        if len(metrics) != 1:
            continue
        (metric,) = metrics
        if metric not in INDEX_METRICS:
            continue
        if chosen is None or (snapshot["as_of_seq"], snapshot["snapshot_id"]) > (
            chosen["as_of_seq"],
            chosen["snapshot_id"],
        ):
            chosen = snapshot
    return chosen


def discover_threshold_notices(
    events: list[dict], snapshots: list[dict], config: OverlayConfig
) -> list[ThresholdNotice]:
    """Derive deterministic player threshold facts from snapshots and tracking frames."""
    if not config.derive_threshold_notices:
        return []
    notices: list[ThresholdNotice] = []
    speed_threshold = config.threshold_for("speed_kmh")
    distance_threshold = config.threshold_for("distance_km")

    player_snapshots = [
        snapshot
        for snapshot in snapshots
        if len(snapshot["entities"]) == 1
        and snapshot["entities"][0]["subject"]["entity_type"] == "player"
    ]
    for snapshot in player_snapshots:
        entity = snapshot["entities"][0]
        player_id = entity["subject"]["entity_id"]
        metrics = entity["metrics"]
        if "top_speed_kmh" in metrics:
            observed = metrics["top_speed_kmh"]
            if observed < speed_threshold:
                continue
            for event in events:
                if event["seq"] > snapshot["as_of_seq"] or event["type"] != "tracking_frame":
                    continue
                player = next(
                    (
                        item
                        for item in event["payload"]["players"]
                        if item["player_id"] == player_id
                        and abs(item["speed_kmh"] - observed) <= 1e-9
                    ),
                    None,
                )
                if player:
                    # The cited snapshot must not be newer than the trigger (contract),
                    # and if the trigger is a frame its speed must equal the indicator.
                    trigger_seq = max(event["seq"], snapshot["as_of_seq"])
                    trigger = next(
                        (item for item in events if item["seq"] == trigger_seq), None
                    )
                    if trigger is not None and trigger["type"] == "tracking_frame":
                        frame_player = next(
                            (
                                item
                                for item in trigger["payload"]["players"]
                                if item["player_id"] == player_id
                            ),
                            None,
                        )
                        if frame_player is None or abs(frame_player["speed_kmh"] - observed) > 1e-9:
                            # The snapshot's as-of frame does not carry the observed
                            # speed, so no contract-valid indicator exists (the trigger
                            # cannot precede the snapshot and the frame check would
                            # fail). Fail closed and document the loss (review F13).
                            continue
                    notices.append(
                        ThresholdNotice(
                            event_seq=trigger_seq,
                            match_time_ms=event["match_time_ms"],
                            player_id=player_id,
                            metric="speed_kmh",
                            snapshot_metric="top_speed_kmh",
                            threshold=speed_threshold,
                            observed=observed,
                            snapshot_id=snapshot["snapshot_id"],
                            match_id=snapshot["match_id"],
                        )
                    )
                    break
        if "distance_km" in metrics:
            observed = metrics["distance_km"]
            if observed >= distance_threshold:
                notices.append(
                    ThresholdNotice(
                        event_seq=snapshot["as_of_seq"],
                        match_time_ms=snapshot["window"]["to_ms"],
                        player_id=player_id,
                        metric="distance_km",
                        snapshot_metric="distance_km",
                        threshold=distance_threshold,
                        observed=observed,
                        snapshot_id=snapshot["snapshot_id"],
                        match_id=snapshot["match_id"],
                    )
                )
    return sorted(notices, key=lambda item: (item.event_seq, item.player_id, item.metric))


def notices_from_documents(
    documents: list[dict], snapshots: list[dict], config: OverlayConfig
) -> list[ThresholdNotice]:
    """Read stats ``threshold`` notices (non-contract docs) into the internal shape.

    The stats lane publishes a notice carrying the snapshot id; anything the
    notice does not state is read from the referenced minimal player snapshot.
    """
    by_id = {snapshot["snapshot_id"]: snapshot for snapshot in snapshots}
    notices: list[ThresholdNotice] = []
    for document in documents:
        if document.get("type") != "threshold":
            raise ValueError("threshold notice must carry type='threshold'")
        snapshot_id = document.get("snapshot_id")
        snapshot = by_id.get(snapshot_id) if snapshot_id else None
        if snapshot is None:
            raise ValueError(f"threshold notice references unknown snapshot {snapshot_id!r}")
        entity = snapshot["entities"][0]
        if entity["subject"]["entity_type"] != "player" or not entity["metrics"]:
            raise ValueError("a threshold snapshot must carry player metrics")
        candidates = {
            name: value
            for name, value in entity["metrics"].items()
            if name in SNAPSHOT_METRIC_TO_INDICATOR
        }
        # The stats notice carries both names: `metric` is the indicator
        # (speed_kmh) and `snapshot_metric` is the key in the snapshot's metrics
        # (top_speed_kmh). Use the snapshot key first; an older notice with only
        # the indicator falls back through the registry, then to the snapshot.
        declared = document.get("snapshot_metric")
        if declared is None:
            indicator = document.get("metric")
            declared = next(
                (
                    name
                    for name, indicator_name in SNAPSHOT_METRIC_TO_INDICATOR.items()
                    if indicator_name == indicator
                ),
                None,
            )
        if declared is not None:
            if declared not in candidates:
                raise ValueError(f"threshold snapshot has no {declared!r} metric")
            snapshot_metric = declared
        else:
            snapshot_metric = next(
                (name for name in SNAPSHOT_METRIC_TO_INDICATOR if name in candidates), None
            )
        if snapshot_metric is None:
            raise ValueError("threshold snapshot carries no indicator metric")
        observed = candidates[snapshot_metric]
        metric = SNAPSHOT_METRIC_TO_INDICATOR[snapshot_metric]
        threshold = document.get("threshold", config.threshold_for(metric))
        if not isinstance(threshold, (int, float)) or isinstance(threshold, bool) or threshold <= 0:
            raise ValueError("threshold notice threshold must be a positive number")
        notices.append(
            ThresholdNotice(
                event_seq=max(
                    int(document.get("event_seq", snapshot["as_of_seq"])),
                    snapshot["as_of_seq"],
                ),
                match_time_ms=document.get("match_time_ms", snapshot["window"]["to_ms"]),
                player_id=entity["subject"]["entity_id"],
                metric=metric,
                snapshot_metric=snapshot_metric,
                threshold=float(threshold),
                observed=float(observed),
                snapshot_id=snapshot["snapshot_id"],
                match_id=snapshot["match_id"],
            )
        )
    return notices


def _merge_notices(
    derived: list[ThresholdNotice], supplied: list[ThresholdNotice]
) -> list[ThresholdNotice]:
    merged: dict[tuple[str, str, str], ThresholdNotice] = {
        (notice.player_id, notice.metric, notice.snapshot_id): notice for notice in derived
    }
    for notice in supplied:
        merged.setdefault((notice.player_id, notice.metric, notice.snapshot_id), notice)
    return sorted(merged.values(), key=lambda item: (item.event_seq, item.player_id, item.metric))


def build_candidates(
    *,
    events: list[dict],
    claims: list[dict],
    verdicts: list[dict],
    snapshots: list[dict],
    profiles: list[dict],
    config: OverlayConfig,
    require_reviewed: bool = False,
    claim_filter: set[str] | None = None,
    threshold_notices: list[dict] | None = None,
    now_ms: int | None = None,
) -> CandidateResult:
    match_id = events[0]["match_id"]
    claims_by_id = {claim["claim_id"]: claim for claim in claims}
    events_by_id = {event["event_id"]: event for event in events}
    events_by_seq = {event["seq"]: event for event in events}
    latest_verdicts = _latest_verdicts(verdicts)
    superseded = _superseded_ids(claims)
    eligibility: dict[int, set[str]] = {}

    def eligible_at(seq: int) -> set[str]:
        if seq not in eligibility:
            eligibility[seq] = {
                claim["claim_id"]
                for claim in contracts.eligible_claims(claims, verdicts, seq)
            }
        return eligibility[seq]

    result = CandidateResult()
    seen_ids: set[str] = set()

    def add(
        kind: str,
        profile: dict,
        trigger_seq: int,
        source: dict,
        payload: dict,
        priority: int,
        *,
        claim_block: list[str] | None = None,
        claim_id: str | None = None,
    ) -> None:
        if claim_filter is not None and claim_id is not None and claim_id not in claim_filter:
            return
        trigger = events_by_seq.get(trigger_seq)
        if trigger is None:
            raise ValueError(f"overlay trigger seq {trigger_seq} is not in the event stream")
        blocked = claim_block or []
        start_ms = trigger["match_time_ms"] + config.compile_delay_ms
        if now_ms is not None:
            # Design: earliest start = max(trigger event time + compile delay, now).
            start_ms = max(start_ms, now_ms)
        identity = (
            kind,
            profile["profile_id"],
            trigger_seq,
            tuple(source.get("claim_ids", ())),
            source.get("snapshot_id"),
            json.dumps(payload, sort_keys=True, separators=(",", ":")),
            priority,
        )
        overlay_id = overlay_id_for(identity)
        if overlay_id in seen_ids:
            return
        seen_ids.add(overlay_id)
        result.candidates.append(
            OverlayCandidate(
                overlay_id=overlay_id,
                kind=kind,
                profile_id=profile["profile_id"],
                lang=profile["lang"],
                match_id=match_id,
                trigger_seq=trigger_seq,
                trigger_time_ms=trigger["match_time_ms"],
                start_ms=start_ms,
                duration_ms=config.duration_for(kind),
                priority=priority,
                source=source,
                payload=payload,
                eligible=not blocked,
                tier="fast" if kind != "lower_third" else "narrative",
                stage_timings={},
                sequence=trigger_seq,
            )
        )

    renderings_by_claim = {
        claim["claim_id"]: {rendering["lang"]: rendering for rendering in claim["renderings"]}
        for claim in claims
    }
    momentum = _momentum_snapshot(snapshots)
    notices = _merge_notices(
        discover_threshold_notices(events, snapshots, config),
        notices_from_documents(threshold_notices, snapshots, config)
        if threshold_notices
        else [],
    )

    for profile in profiles:
        for claim in claims:
            claim_id = claim["claim_id"]
            rendering = renderings_by_claim[claim_id].get(profile["lang"])
            unreviewed = (
                rendering is not None
                and require_reviewed
                and profile["lang"] != "en"
                and not rendering["human_reviewed"]
            )
            if unreviewed:
                # Fail closed: an unreviewed translation never produces an overlay.
                result.review_omitted += 1
                continue
            verdict = latest_verdicts.get(claim_id, {})
            is_superseded = claim_id in superseded
            is_eligible = claim_id in eligible_at(claim["as_of_seq"])
            if is_superseded and verdict.get("status") == "verified":
                # No contract drop reason exists for a verified-but-superseded claim.
                continue
            claim_block = [] if is_eligible else [claim_id]
            priority = priority_for_claim(claim, profile, claims_by_id, events_by_id)
            if claim["assertion"]["kind"] != "metric_value":
                if rendering is None:
                    continue
                add(
                    "lower_third",
                    profile,
                    claim["as_of_seq"],
                    {"claim_ids": [claim_id]},
                    {
                        "kicker": kicker_for(claim),
                        "text": rendering["text"],
                        "highlight_player_ids": _highlight_players(
                            claim, claims_by_id, events_by_id
                        ),
                    },
                    priority,
                    claim_block=claim_block,
                    claim_id=claim_id,
                )
            else:
                metric = claim["assertion"]["metric"]
                snapshot = _stat_snapshot(
                    snapshots, claim["assertion"]["subject"], metric, claim["as_of_seq"]
                )
                source = {"claim_ids": [claim_id]}
                if snapshot is not None:
                    source["snapshot_id"] = snapshot["snapshot_id"]
                add(
                    "stat_card",
                    profile,
                    claim["as_of_seq"],
                    source,
                    {
                        "metrics": [
                            {
                                "claim_id": claim_id,
                                "subject": claim["assertion"]["subject"],
                                "metric": metric,
                                "value": claim["assertion"]["value"],
                                "unit": contracts.METRIC_UNITS[metric],
                            }
                        ]
                    },
                    priority,
                    claim_block=claim_block,
                    claim_id=claim_id,
                )
        if momentum is not None:
            metric = next(iter(momentum["entities"][0]["metrics"]))
            add(
                "momentum_bar",
                profile,
                momentum["as_of_seq"],
                {"claim_ids": [], "snapshot_id": momentum["snapshot_id"]},
                {
                    "metric": metric,
                    "window": momentum["window"],
                    "values": [
                        {
                            "team_id": entity["subject"]["entity_id"],
                            "value": entity["metrics"][metric],
                        }
                        for entity in momentum["entities"]
                    ],
                },
                priority_for_source("momentum_bar", profile, config, metric=metric),
            )
        for notice in notices:
            focus = profile.get("focus", {})
            priority = priority_for_source("player_tag", profile, config, metric=notice.metric)
            if focus.get("kind") == "player" and focus.get("player_id") == notice.player_id:
                priority = min(100, priority + 15)
            add(
                "player_tag",
                profile,
                notice.event_seq,
                {"claim_ids": [], "snapshot_id": notice.snapshot_id},
                {
                    "player_id": notice.player_id,
                    "indicator": {
                        "metric": notice.metric,
                        "threshold": notice.threshold,
                        "observed": notice.observed,
                    },
                },
                priority,
            )
        focus = profile.get("focus", {})
        if focus.get("kind") == "player":
            player_id = focus["player_id"]
            event = next(
                (
                    item
                    for item in events
                    if item["type"] == "tracking_frame"
                    and player_id in {player["player_id"] for player in item["payload"]["players"]}
                ),
                None,
            )
            if event:
                event = max(
                    (
                        candidate
                        for candidate in events
                        if candidate["type"] == "tracking_frame"
                        and player_id
                        in {player["player_id"] for player in candidate["payload"]["players"]}
                        and candidate["seq"] <= event["seq"] + 1
                    ),
                    key=lambda item: item["seq"],
                    default=event,
                )
                add(
                    "player_tag",
                    profile,
                    event["seq"],
                    {"claim_ids": []},
                    {"player_id": player_id, "indicator": None},
                    priority_for_source("player_tag", profile, config),
                )
    return result
