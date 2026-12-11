"""Compile fixture or live documents into a resolved overlay stream."""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime

import validate as contracts

from receipts_common.telemetry import stage_span

from .config import OverlayConfig
from .metrics import LatencyAccumulator
from .models import CompileMetrics, CompileResult
from .resolver import CAPACITY, resolve
from .triggers import build_candidates

STAGES = ("interpret", "explain", "verify", "render")
SHOWN = ("scheduled", "preempted")


@dataclass(frozen=True, slots=True)
class FixedClock:
    value: str

    def now(self) -> str:
        return self.value


def _timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _validate_inputs(
    *,
    events: list[dict],
    claims: list[dict],
    verdicts: list[dict],
    snapshots: list[dict],
    profiles: list[dict],
) -> None:
    errors: list[str] = []
    for event in events:
        errors += [
            f"event seq {event.get('seq')}: {message}"
            for message in contracts.validate_event(event)
        ]
    for claim in claims:
        errors += [
            f"claim {claim.get('claim_id')}: {message}"
            for message in contracts.validate_claim(claim)
        ]
    for verdict in verdicts:
        errors += [
            f"verdict {verdict.get('verdict_id')}: {message}"
            for message in contracts.validate_verdict(verdict)
        ]
    for snapshot in snapshots:
        errors += [
            f"snapshot {snapshot.get('snapshot_id')}: {message}"
            for message in contracts.validate_snapshot(snapshot)
        ]
    for profile in profiles:
        errors += [
            f"profile {profile.get('profile_id')}: {message}"
            for message in contracts.validate_profile(profile)
        ]
    if errors:
        raise ValueError("invalid overlay inputs: " + "; ".join(errors[:5]))
    semantic = contracts.check_event_stream(events)
    if semantic:
        raise ValueError("invalid overlay inputs: " + "; ".join(semantic[:5]))


@contextmanager
def _stage(
    stage: str, timings: dict[str, int], enabled: bool, *, match_id: str
) -> Iterator[None]:
    if not enabled:
        yield
        return
    started = time.perf_counter()
    try:
        with stage_span(stage, match_id=match_id):
            yield
    finally:
        timings[stage] = max(0, int(round((time.perf_counter() - started) * 1000)))


def latest_verdicts(verdicts: list[dict]) -> dict[str, dict]:
    latest: dict[str, dict] = {}
    for verdict in verdicts:
        current = latest.get(verdict["claim_id"])
        if current is None or (verdict["attempt"], verdict["verdict_id"]) > (
            current["attempt"],
            current["verdict_id"],
        ):
            latest[verdict["claim_id"]] = verdict
    return latest


def count_shown_ineligible(overlays: list[dict], claims: list[dict], verdicts: list[dict]) -> int:
    """Shown overlays that cite an unverified or superseded claim (must be zero)."""
    latest = latest_verdicts(verdicts)
    superseded = {claim["supersedes"] for claim in claims if "supersedes" in claim}
    count = 0
    for overlay in overlays:
        if overlay["disposition"] not in SHOWN:
            continue
        for claim_id in overlay["source"]["claim_ids"]:
            if latest.get(claim_id, {}).get("status") != "verified" or claim_id in superseded:
                count += 1
                break
    return count


def compile_overlays(
    *,
    events: list[dict],
    claims: list[dict],
    verdicts: list[dict],
    snapshots: list[dict],
    profiles: list[dict],
    clock: FixedClock | None = None,
    config: OverlayConfig | None = None,
    require_reviewed: bool = False,
    claim_filter: set[str] | None = None,
    threshold_notices: list[dict] | None = None,
    stage_timings: dict[str, int] | None = None,
    now_ms: int | None = None,
) -> CompileResult:
    if not events:
        raise ValueError("overlay compilation needs at least one event")
    if not profiles:
        raise ValueError("overlay compilation needs at least one active profile")
    if now_ms is not None and (not isinstance(now_ms, int) or now_ms < 0):
        raise ValueError("now_ms must be a non-negative integer match time")
    _validate_inputs(
        events=events, claims=claims, verdicts=verdicts, snapshots=snapshots, profiles=profiles
    )
    config = config or OverlayConfig()
    for kind in CAPACITY:
        if config.queue_limit_for(kind) < contracts.MAX_QUEUE_DELAY_MS[kind]:
            raise ValueError(
                f"queue limit for {kind} is {config.queue_limit_for(kind)} ms but the "
                "contract cannot represent a stale drop below "
                f"{contracts.MAX_QUEUE_DELAY_MS[kind]} ms"
            )
    match_id = events[0]["match_id"]
    events_by_seq = {event["seq"]: event for event in events}
    measure = stage_timings is None
    timings: dict[str, int] = {} if measure else dict(stage_timings)

    with _stage("interpret", timings, measure, match_id=match_id):
        built = build_candidates(
            events=events,
            claims=claims,
            verdicts=verdicts,
            snapshots=snapshots,
            profiles=profiles,
            config=config,
            require_reviewed=require_reviewed,
            claim_filter=claim_filter,
            threshold_notices=threshold_notices,
            now_ms=now_ms,
        )

    profiles_by_id = {profile["profile_id"]: profile for profile in profiles}
    metrics = CompileMetrics(review_omitted=built.review_omitted)
    with _stage("render", timings, measure, match_id=match_id):
        eligible_candidates = []
        for candidate in built.candidates:
            profile = profiles_by_id[candidate.profile_id]
            if candidate.priority < config.density_floor_for(profile["density"]):
                metrics.density_omitted += 1
                continue
            eligible_candidates.append(candidate)
        decisions = resolve(eligible_candidates, config)
        compiled_at = (clock or FixedClock(_utc_now())).now()
        overlays: list[dict] = []
        latency = LatencyAccumulator()
        stages_ms = {stage: int(timings.get(stage, 0)) for stage in STAGES}
        for decision in decisions:
            candidate = decision.candidate
            trigger = events_by_seq[candidate.trigger_seq]
            # emitted_at is optional in the event contract (a file written by
            # `generator generate` has none). Never invent one: without it the
            # latency block is omitted (the schema requires event_emitted_at
            # whenever latency is present) and the aggregate records nothing.
            emitted_at = trigger.get("emitted_at")
            overlay = {
                "schema_version": "1.0.0",
                "overlay_id": candidate.overlay_id,
                "match_id": candidate.match_id,
                "kind": candidate.kind,
                "disposition": decision.disposition,
                "priority": candidate.priority,
                "lang": candidate.lang,
                "profile_id": candidate.profile_id,
                "timing": {
                    "trigger_seq": candidate.trigger_seq,
                    "start_ms": candidate.start_ms,
                    "duration_ms": candidate.duration_ms,
                },
                "source": candidate.source,
                "payload": candidate.payload,
            }
            if emitted_at is not None:
                overlay["latency"] = {
                    "event_emitted_at": emitted_at,
                    "compiled_at": compiled_at,
                    "stages_ms": stages_ms,
                }
            if decision.drop_reason:
                overlay["drop_reason"] = decision.drop_reason
            if decision.displaced_by:
                overlay["displaced_by"] = decision.displaced_by
            schema_errors = contracts.validate_overlay(overlay)
            if schema_errors:
                raise ValueError(
                    f"compiled overlay {candidate.overlay_id} is invalid: "
                    + "; ".join(schema_errors[:5])
                )
            overlays.append(overlay)
            metrics.by_kind[candidate.kind] = metrics.by_kind.get(candidate.kind, 0) + 1
            if emitted_at is not None:
                total_ms = int(
                    round(
                        (_timestamp(compiled_at) - _timestamp(emitted_at)).total_seconds()
                        * 1000
                    )
                )
                latency.record(candidate.kind, candidate.tier, total_ms)
        metrics.latency = latency.as_dict()
        metrics.unverified_shown = count_shown_ineligible(overlays, claims, verdicts)
        errors = contracts.check_overlays(
            overlays,
            claims,
            events,
            verdicts,
            require_reviewed=require_reviewed,
            snapshots=snapshots,
            profiles=profiles,
        )
        if errors:
            raise ValueError("compiled overlay stream is invalid: " + "; ".join(errors[:5]))
    return CompileResult(overlays, metrics)
