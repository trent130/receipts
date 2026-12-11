"""Match state: the materialized view the Recap Editor and personalizer read.

Everything in it is derivable from the stream, snapshots, claims and verdicts,
and is re-checked with the frozen contract before it is returned.
"""

from __future__ import annotations

import stats_ref
import validate as contracts

from receipts_common.io import ContractViolation

SCHEMA_VERSION = "1.0.0"


def build_match_state(
    events: list[dict],
    snapshots: list[dict],
    claims: list[dict],
    verdicts: list[dict],
    as_of_seq: int,
) -> dict:
    if not events:
        raise ValueError("match state needs the event stream")
    if not 1 <= as_of_seq <= len(events):
        raise ValueError("as_of_seq must be inside the stream")
    for document, validator in (
        *((event, contracts.validate_event) for event in events),
        *((snapshot, contracts.validate_snapshot) for snapshot in snapshots),
        *((claim, contracts.validate_claim) for claim in claims),
        *((verdict, contracts.validate_verdict) for verdict in verdicts),
    ):
        errors = validator(document)
        if errors:
            raise ContractViolation("documents", errors)

    now = events[as_of_seq - 1]["match_time_ms"]
    status = "live"
    for event in reversed(events[:as_of_seq]):
        if event["type"] == "period_end":
            status = "full_time" if event["payload"]["is_final"] else "half_time"
            break
        if event["type"] == "period_start":
            break

    context = stats_ref.StatsContext(events, as_of_seq)
    teams = [team["team_id"] for team in events[0]["payload"]["teams"]]
    score = [
        {
            "team_id": team_id,
            "goals": int(
                context.metric(
                    {"entity_type": "team", "entity_id": team_id},
                    "goals",
                    {"from_ms": 0, "to_ms": now},
                )
                or 0
            ),
        }
        for team_id in teams
    ]

    window = {"from_ms": 0, "to_ms": now}
    snapshot = next(
        (
            candidate
            for candidate in snapshots
            if candidate["as_of_seq"] == as_of_seq and candidate["window"] == window
        ),
        None,
    )
    if snapshot is None:
        raise ValueError(f"no whole-match snapshot at as_of_seq {as_of_seq}")

    eligible = contracts.eligible_claims(claims, verdicts, as_of_seq)[:12]
    state = {
        "schema_version": SCHEMA_VERSION,
        "match_id": events[0]["match_id"],
        "as_of_seq": as_of_seq,
        "status": status,
        "score": score,
        "snapshot_id": snapshot["snapshot_id"],
        "key_moments": [
            {"claim_id": claim["claim_id"], "rank": rank}
            for rank, claim in enumerate(eligible, start=1)
        ],
    }
    errors = contracts.validate_match_state(state)
    if errors:
        raise ContractViolation("matchstate", errors)
    errors = contracts.check_match_state(state, events, claims, verdicts, snapshots)
    if errors:
        raise ContractViolation("matchstate", errors)
    return state
