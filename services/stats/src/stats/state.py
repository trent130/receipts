"""Match state builder (requirements 3.1 and 3.2).

The state is a materialized view: status and score are derived from the event log through
``stats_ref``, the whole-match snapshot is requested by id, and key moments are the top of
the Store's eligible claims. The finished document is checked by both the schema validator
and ``check_match_state`` before it can leave the service.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import validate as contracts

from .service import (
    SCHEMA_VERSION,
    StatsDocumentError,
    StatsRequestError,
    StatsService,
)

# The whole-match request used by contracts/examples/valid/match_state.json. Order is
# stable so an identical earlier snapshot (task 1, standing scheduler) is reused by id.
MATCH_STATE_TEAM_METRICS = (
    "goals",
    "shots",
    "xg",
    "possession_pct",
    "control_index",
    "pressures",
    "ppda",
)
MATCH_STATE_MATCH_METRICS = ("max_ball_speed_kmh",)


def whole_match_requests(
    service: StatsService, match_id: str
) -> list[dict[str, Any]]:
    """The whole-match snapshot request a match state cites (stable order)."""
    requests: list[dict[str, Any]] = [
        {
            "subject": {"entity_type": "team", "entity_id": team_id},
            "metrics": list(MATCH_STATE_TEAM_METRICS),
        }
        for team_id in service.teams
    ]
    requests.append(
        {
            "subject": {"entity_type": "match", "entity_id": match_id},
            "metrics": list(MATCH_STATE_MATCH_METRICS),
        }
    )
    return requests


def _status(events: list[dict[str, Any]], as_of_seq: int) -> str:
    for event in reversed(events[:as_of_seq]):
        if event["type"] == "period_end":
            return "full_time" if event["payload"]["is_final"] else "half_time"
        if event["type"] == "period_start":
            break
    return "live"


def whole_match_snapshot(
    service: StatsService,
    match_id: str,
    as_of_seq: int,
) -> dict[str, Any]:
    """Compute and validate the whole-match snapshot at ``as_of_seq``.

    This is the producer side of the match-state contract: the snapshot covers
    0 ms to the as-of event and cites the same as_of_seq. The standing scheduler
    emits one on its schedule and at period boundaries; this call fills any
    other as-of point, and the dedupe cache returns the same id for a repeat.
    """
    service._check_match(match_id)
    now = service.match_time_ms(as_of_seq)
    if now <= 0:
        raise StatsRequestError(
            "whole-match snapshot needs a positive match time at the as-of event"
        )
    snapshot = service.snapshot(
        match_id,
        as_of_seq,
        {"from_ms": 0, "to_ms": now},
        whole_match_requests(service, match_id),
    )
    errors = contracts.validate_snapshot(snapshot)
    if errors:
        raise StatsDocumentError(
            "stats engine built an invalid whole-match snapshot: " + "; ".join(errors[:5])
        )
    errors = contracts.check_snapshots([snapshot], service.events)
    if errors:
        raise StatsDocumentError(
            "stats engine built an inconsistent whole-match snapshot: "
            + "; ".join(errors[:5])
        )
    return snapshot


def build_match_state(
    service: StatsService,
    store: Any,
    match_id: str,
    as_of_seq: int,
) -> dict[str, Any]:
    """Build and fully validate one match state, or raise rather than emit a bad one."""
    if store is None:
        raise StatsRequestError("match state needs a document store")
    service._check_match(match_id)
    now = service.match_time_ms(as_of_seq)
    if now <= 0:
        raise StatsRequestError(
            "match state needs a positive match time for the whole-match window"
        )

    score: list[dict[str, Any]] = []
    for team_id in service.teams:
        result = service.recompute(
            {"entity_type": "team", "entity_id": team_id},
            "goals",
            {"from_ms": 0, "to_ms": now},
            as_of_seq,
            match_id=match_id,
        )
        goals = result["value"]
        if (
            goals is None
            or not isinstance(goals, (int, float))
            or isinstance(goals, bool)
            or not math.isfinite(goals)
            or int(goals) != goals
        ):
            raise StatsDocumentError(
                f"match state: goals for {team_id} is not a finite integer"
            )
        score.append({"team_id": team_id, "goals": int(goals)})

    snapshot = whole_match_snapshot(service, match_id, as_of_seq)

    key_moments = [
        {"claim_id": claim["claim_id"], "rank": rank}
        for rank, claim in enumerate(
            store.eligible_claims(match_id, as_of_seq)[:12], start=1
        )
    ]
    state = {
        "schema_version": SCHEMA_VERSION,
        "match_id": match_id,
        "as_of_seq": as_of_seq,
        "status": _status(service.events, as_of_seq),
        "score": score,
        "snapshot_id": snapshot["snapshot_id"],
        "key_moments": key_moments,
    }

    errors = contracts.validate_match_state(state)
    if errors:
        raise StatsDocumentError(
            "stats engine built an invalid match state: " + "; ".join(errors[:5])
        )

    claims = store.list_documents("claims", match_id)
    verdicts = store.list_documents("verdicts", match_id)
    errors = contracts.check_match_state(
        state, service.events, claims, verdicts, [snapshot]
    )
    if errors:
        raise StatsDocumentError(
            "stats engine built an inconsistent match state: " + "; ".join(errors[:5])
        )
    return state


class MatchStateBuilder:
    """Boundary and on-demand refresh for the runner (task 6)."""

    def __init__(self, service: StatsService, store: Any | None = None) -> None:
        self._service = service
        self._store = store if store is not None else service.store

    def build(self, as_of_seq: int, *, match_id: str | None = None) -> dict[str, Any]:
        return build_match_state(
            self._service,
            self._store,
            match_id if match_id is not None else self._service.match_id,
            as_of_seq,
        )

    def on_event(self, event: Mapping[str, Any]) -> dict[str, Any] | None:
        """Return a state for a period boundary, or None for other events.

        The opening period_start is at 0 ms; a whole-match window would be [0, 0],
        which the contract forbids, so no state is emitted for it. A boundary claim
        is checked against the ingested stream before it can trigger a build.
        """
        if not isinstance(event, Mapping):
            raise ValueError("event must be a mapping")
        as_of_seq = event.get("seq")
        if not isinstance(as_of_seq, int) or isinstance(as_of_seq, bool):
            raise ValueError("boundary event seq must be an integer")
        self._service.match_time_ms(as_of_seq)
        actual = self._service.events[as_of_seq - 1]
        if dict(event) != actual:
            raise StatsRequestError(
                f"boundary event does not match the ingested event at seq {as_of_seq}"
            )
        if actual["type"] not in ("period_start", "period_end"):
            return None
        if self._service.match_time_ms(as_of_seq) <= 0:
            return None
        return self.build(as_of_seq)
