"""Internal candidate and compilation result models."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any


def overlay_key(overlay: dict[str, Any]) -> tuple:
    """Content identity of an overlay, stable across recompilations of the full stream."""
    source = overlay["source"]
    return (
        overlay["kind"],
        overlay["profile_id"],
        overlay["timing"]["trigger_seq"],
        tuple(source.get("claim_ids", ())),
        source.get("snapshot_id"),
        json.dumps(overlay["payload"], sort_keys=True, separators=(",", ":")),
    )



@dataclass(frozen=True, slots=True)
class OverlayCandidate:
    overlay_id: str
    kind: str
    profile_id: str
    lang: str
    match_id: str
    trigger_seq: int
    trigger_time_ms: int
    start_ms: int
    duration_ms: int
    priority: int
    source: dict[str, Any]
    payload: dict[str, Any]
    eligible: bool
    tier: str
    stage_timings: dict[str, int]
    sequence: int


@dataclass(frozen=True, slots=True)
class ResolvedDecision:
    candidate: OverlayCandidate
    disposition: str
    drop_reason: str | None = None
    displaced_by: str | None = None


@dataclass(slots=True)
class CompileMetrics:
    unverified_shown: int = 0
    density_omitted: int = 0
    review_omitted: int = 0
    by_kind: dict[str, int] = field(default_factory=dict)
    latency: dict[str, dict[str, dict[str, int]]] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "shown_unverified_claims": self.unverified_shown,
            "density_omitted": self.density_omitted,
            "review_omitted": self.review_omitted,
            "by_kind": dict(self.by_kind),
            "latency_ms": self.latency,
        }


@dataclass(frozen=True, slots=True)
class CompileResult:
    overlays: list[dict[str, Any]]
    metrics: CompileMetrics

    def streams_by_profile(self, profiles: list[dict]) -> dict[str, list[dict[str, Any]]]:
        """One deterministic overlay stream per active profile, in profile input order."""
        streams: dict[str, list[dict[str, Any]]] = {
            profile["profile_id"]: [] for profile in profiles
        }
        for overlay in self.overlays:
            streams.setdefault(overlay["profile_id"], []).append(overlay)
        return streams
