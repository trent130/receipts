"""Match state: the materialized view the Recap Editor and personalizer read.

Everything in it is derivable from the stream, snapshots, claims and verdicts,
and is re-checked with the frozen contract before it is returned.
"""

from __future__ import annotations

from collections.abc import Callable

import stats_ref
import validate as contracts

from receipts_common.io import ContractViolation

SCHEMA_VERSION = "1.0.0"

#: Builds the whole-match snapshot at one as_of when the stream has none.
#: It is injected by the caller (the demo wires the stats service) so this
#: service never imports another lane; the returned document is validated here.
WholeMatchSnapshot = Callable[[int], dict]


def _whole_match_snapshot_at(
    events: list[dict],
    snapshots: list[dict],
    as_of_seq: int,
    window: dict[str, int],
    provider: WholeMatchSnapshot | None,
) -> dict:
    """Return the validated whole-match snapshot, or fail closed.

    A snapshot already on the stream at exactly ``as_of_seq`` and ``window`` is
    reused. Otherwise the injected provider must compute one; nothing is
    inferred from an older standing snapshot, because a match state may only
    cite a snapshot at its own as-of point.
    """
    existing = next(
        (
            candidate
            for candidate in snapshots
            if candidate["as_of_seq"] == as_of_seq and candidate["window"] == window
        ),
        None,
    )
    if existing is not None:
        return existing
    if provider is None:
        raise ValueError(
            f"no whole-match snapshot at as_of_seq {as_of_seq}; the stats runner "
            "emits one at period boundaries and on its schedule, and a mid-match "
            "cut needs a validated whole-match snapshot provider"
        )
    snapshot = provider(as_of_seq)
    if not isinstance(snapshot, dict):
        raise ContractViolation(
            "snapshots", ["the whole-match snapshot provider did not return a document"]
        )
    errors = contracts.validate_snapshot(snapshot)
    if errors:
        raise ContractViolation("snapshots", errors)
    expected_match = events[0]["match_id"]
    if snapshot["match_id"] != expected_match:
        raise ContractViolation(
            "snapshots",
            [f"whole-match snapshot match_id {snapshot['match_id']!r} is not {expected_match!r}"],
        )
    if snapshot["as_of_seq"] != as_of_seq:
        raise ContractViolation(
            "snapshots",
            [
                f"whole-match snapshot is at as_of_seq {snapshot['as_of_seq']} "
                f"but the state needs {as_of_seq}"
            ],
        )
    if snapshot["window"] != window:
        raise ContractViolation(
            "snapshots",
            [f"whole-match snapshot window {snapshot['window']} is not {window}"],
        )
    errors = contracts.check_snapshots([snapshot], events)
    if errors:
        raise ContractViolation("snapshots", errors)
    return snapshot


def build_match_state(
    events: list[dict],
    snapshots: list[dict],
    claims: list[dict],
    verdicts: list[dict],
    as_of_seq: int,
    *,
    whole_match_snapshot: WholeMatchSnapshot | None = None,
) -> dict:
    """Build and validate one match state at ``as_of_seq``.

    ``snapshots`` is the state available on the stream. When it has no
    whole-match snapshot at the requested as-of, ``whole_match_snapshot`` may
    compute one; without it the build fails closed rather than borrowing an
    older snapshot or inventing one.
    """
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
    snapshot = _whole_match_snapshot_at(
        events, snapshots, as_of_seq, window, whole_match_snapshot
    )
    available = list(snapshots)
    if not any(candidate is snapshot for candidate in available):
        available.append(snapshot)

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
    errors = contracts.check_match_state(state, events, claims, verdicts, available)
    if errors:
        raise ContractViolation("matchstate", errors)
    return state
