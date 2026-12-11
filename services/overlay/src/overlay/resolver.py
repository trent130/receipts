"""Collision-aware overlay timeline resolution."""

from __future__ import annotations

from .config import OverlayConfig
from .models import OverlayCandidate, ResolvedDecision

CAPACITY = {"lower_third": 1, "stat_card": 1, "momentum_bar": 1, "player_tag": 3}


def resolve(candidates: list[OverlayCandidate], config: OverlayConfig) -> list[ResolvedDecision]:
    for candidate in candidates:
        if candidate.start_ms < candidate.trigger_time_ms:
            raise ValueError(
                f"{candidate.overlay_id} starts before its trigger event "
                f"({candidate.start_ms} < {candidate.trigger_time_ms})"
            )
        if candidate.kind not in CAPACITY:
            raise ValueError(f"unknown overlay kind {candidate.kind!r}")
    ordered = sorted(
        candidates,
        key=lambda item: (item.start_ms, -item.priority, -item.sequence, item.overlay_id),
    )
    decisions: dict[str, ResolvedDecision] = {}
    active: dict[str, list[OverlayCandidate]] = {kind: [] for kind in CAPACITY}

    def end(item: OverlayCandidate, at: int) -> int:
        decision = decisions[item.overlay_id]
        if decision.disposition == "preempted" and decision.displaced_by:
            displacer_start = next(
                x.start_ms for x in ordered if x.overlay_id == decision.displaced_by
            )
            if displacer_start <= at:
                return displacer_start
            return min(
                item.start_ms + item.duration_ms,
                displacer_start,
            )
        return item.start_ms + item.duration_ms

    for candidate in ordered:
        active = {
            kind: [
                item
                for item in items
                if item.start_ms <= candidate.start_ms < end(item, candidate.start_ms)
            ]
            for kind, items in active.items()
        }
        if not candidate.eligible:
            decisions[candidate.overlay_id] = ResolvedDecision(candidate, "dropped", "unverified")
            continue
        delay = max(0, candidate.start_ms - candidate.trigger_time_ms)
        if delay > config.queue_limit_for(candidate.kind):
            decisions[candidate.overlay_id] = ResolvedDecision(candidate, "dropped", "stale")
            continue
        occupants = active[candidate.kind]
        if len(occupants) < CAPACITY[candidate.kind]:
            decisions[candidate.overlay_id] = ResolvedDecision(candidate, "scheduled")
            active[candidate.kind].append(candidate)
            continue
        visible = [
            item
            for item in occupants
            if not (
                decisions.get(item.overlay_id)
                and decisions[item.overlay_id].disposition == "preempted"
            )
        ]
        lower = [
            item
            for item in visible
            if item.priority <= candidate.priority and item.start_ms < candidate.start_ms
        ]
        started = lower
        victim = (
            min(
                started,
                key=lambda item: (item.priority, -item.sequence, item.overlay_id),
            )
            if started
            else None
        )
        can_preempt = (
            config.preemption_enabled
            and victim is not None
            and victim.start_ms < candidate.start_ms
            and candidate.priority >= victim.priority
        )
        if can_preempt:
            decisions[victim.overlay_id] = ResolvedDecision(
                victim, "preempted", displaced_by=candidate.overlay_id
            )
            decisions[candidate.overlay_id] = ResolvedDecision(candidate, "scheduled")
            active[candidate.kind] = [
                item for item in occupants if item.overlay_id != victim.overlay_id
            ] + [candidate]
        else:
            decisions[candidate.overlay_id] = ResolvedDecision(candidate, "dropped", "collision")
    return [decisions[item.overlay_id] for item in ordered]
