"""Deterministic Rules Analyst over validated event and stats documents."""

from __future__ import annotations

import copy
import hashlib
from typing import Any

import validate as contracts

from receipts_common.io import ContractViolation

from .ids import ClaimIdAllocator
from .templates import renderings

SCHEMA_VERSION = "1.0.0"
AGENT_VERSION = "0.1.0"
HIGH_XG_THRESHOLD = 0.25


def _run_id(agent: str, match_id: str, seq: int, marker: str) -> str:
    digest = hashlib.sha256(f"{agent}:{match_id}:{seq}:{marker}".encode()).hexdigest()
    return f"run_{digest[:12]}"


def _entity(entity_type: str, entity_id: str) -> dict[str, str]:
    return {"entity_type": entity_type, "entity_id": entity_id}


def _window(from_ms: int, to_ms: int) -> dict[str, int]:
    return {"from_ms": from_ms, "to_ms": to_ms}


def _validate_events(events: list[dict]) -> None:
    errors: list[str] = []
    for event in events:
        errors.extend(contracts.validate_event(event))
    if errors:
        raise ContractViolation("events", errors)
    errors = contracts.check_event_stream(events)
    if errors:
        raise ContractViolation("events", errors)


class RulesAnalyst:
    """Turn deterministic triggers into schema-valid claims without an LLM call."""

    def __init__(
        self,
        ids: ClaimIdAllocator | None = None,
        *,
        agent_version: str = AGENT_VERSION,
    ) -> None:
        self.ids = ids or ClaimIdAllocator()
        self.agent_version = agent_version

    def claims(
        self,
        events: list[dict],
        *,
        snapshots: list[dict] | None = None,
        threshold_notices: list[dict] | None = None,
    ) -> list[dict]:
        if not events:
            return []
        _validate_events(events)
        snapshot_docs = list(snapshots or [])
        for snapshot in snapshot_docs:
            errors = contracts.validate_snapshot(snapshot)
            if errors:
                raise ContractViolation("snapshots", errors)

        match_id = events[0]["match_id"]
        metadata = events[0]["payload"]
        teams = {team["team_id"]: team for team in metadata["teams"]}
        players = {player["player_id"]: player for player in metadata["players"]}
        first_seq = 1
        score = {team_id: 0 for team_id in teams}
        previous_leader: str | None = None
        claims: list[dict] = []
        snapshots_by_id = {snapshot["snapshot_id"]: snapshot for snapshot in snapshot_docs}

        def add(
            *,
            seq: int,
            assertion: dict[str, Any],
            evidence: list[dict[str, Any]],
            values: dict[str, str | int | float],
            salience: float,
            marker: str,
            template_kind: str,
        ) -> None:
            claim = {
                "schema_version": SCHEMA_VERSION,
                "claim_id": self.ids.allocate("claim", match_id),
                "match_id": match_id,
                "as_of_seq": seq,
                "produced_by": {
                    "agent": "analyst",
                    "run_id": _run_id("analyst", match_id, seq, marker),
                    "agent_version": self.agent_version,
                },
                "assertion": assertion,
                "evidence": evidence,
                "depends_on": [],
                "renderings": renderings(template_kind, values),
                "salience": max(0.0, min(1.0, salience)),
            }
            errors = contracts.validate_claim(claim)
            if errors:
                raise ContractViolation("claims", errors)
            claims.append(claim)

        for event in events:
            if event["type"] == "shot":
                payload = event["payload"]
                team = teams[event["team_id"]]
                player = players[event["player_id"]]
                xg = float(payload["xg"])
                values = {
                    "player": player["name"],
                    "team": team["name"],
                    "xg": f"{xg:.2f}",
                }
                if payload["outcome"] == "goal":
                    score[event["team_id"]] += 1
                    add(
                        seq=event["seq"],
                        assertion={
                            "kind": "event_occurred",
                            "event_type": "shot",
                            "subject": _entity("player", event["player_id"]),
                            "window": _window(
                                max(0, event["match_time_ms"] - 1), event["match_time_ms"]
                            ),
                            "attributes": {"outcome": "goal", "xg": xg},
                        },
                        evidence=[
                            {"kind": "event", "event_id": event["event_id"], "role": "primary"}
                        ],
                        values=values,
                        salience=0.96,
                        marker="goal",
                        template_kind="goal",
                    )
                    leader = max(score, key=lambda team_id: (score[team_id], team_id))
                    trailer = next(t for t in teams if t != leader)
                    if score[leader] > score[trailer] and event["match_time_ms"] > 0:
                        if previous_leader not in (None, leader):
                            add(
                                seq=event["seq"],
                                assertion={
                                    "kind": "metric_comparison",
                                    "metric": "goals",
                                    "window": _window(0, event["match_time_ms"]),
                                    "left": _entity("team", leader),
                                    "right": _entity("team", trailer),
                                    "relation": "greater",
                                    "margin_min": score[leader] - score[trailer],
                                },
                                evidence=[
                                    {
                                        "kind": "seq_range",
                                        "from_seq": 1,
                                        "to_seq": event["seq"],
                                        "role": "primary",
                                    }
                                ],
                                values={
                                    "leader": teams[leader]["name"],
                                    "trailer": teams[trailer]["name"],
                                    "leader_goals": score[leader],
                                    "trailer_goals": score[trailer],
                                },
                                salience=0.88,
                                marker="lead-change",
                                template_kind="lead_change",
                            )
                        previous_leader = leader
                elif xg >= HIGH_XG_THRESHOLD:
                    add(
                        seq=event["seq"],
                        assertion={
                            "kind": "metric_value",
                            "subject": _entity("team", event["team_id"]),
                            "metric": "xg",
                            "window": _window(0, event["match_time_ms"]),
                            "op": "gte",
                            "value": HIGH_XG_THRESHOLD,
                        },
                        evidence=[
                            {"kind": "event", "event_id": event["event_id"], "role": "primary"}
                        ],
                        values=values,
                        salience=0.72,
                        marker="high-xg",
                        template_kind="high_xg",
                    )

            if event["type"] == "period_end" and event["seq"] > first_seq:
                home, away = [team for team in teams if teams[team]["side"] == "home"], [
                    team for team in teams if teams[team]["side"] == "away"
                ]
                if not home or not away:
                    continue
                home_id, away_id = home[0], away[0]
                values = {
                    "home_goals": score[home_id],
                    "away_goals": score[away_id],
                    "leader": "",
                    "trailer": "",
                    "leader_goals": 0,
                    "trailer_goals": 0,
                }
                if score[home_id] == score[away_id]:
                    template_kind = "period_level"
                    relation = "roughly_equal"
                    left_id, right_id = home_id, away_id
                    margin = 0
                else:
                    left_id = home_id if score[home_id] > score[away_id] else away_id
                    right_id = away_id if left_id == home_id else home_id
                    values.update(
                        leader=teams[left_id]["name"],
                        trailer=teams[right_id]["name"],
                        leader_goals=score[left_id],
                        trailer_goals=score[right_id],
                    )
                    template_kind = "period_score"
                    relation = "greater"
                    margin = score[left_id] - score[right_id]
                add(
                    seq=event["seq"],
                    assertion={
                        "kind": "metric_comparison",
                        "metric": "goals",
                        "window": _window(0, event["match_time_ms"]),
                        "left": _entity("team", left_id),
                        "right": _entity("team", right_id),
                        "relation": relation,
                        "margin_min": margin,
                    },
                    evidence=[
                        {
                            "kind": "seq_range",
                            "from_seq": 1,
                            "to_seq": event["seq"],
                            "role": "primary",
                        }
                    ],
                    values=values,
                    salience=0.78,
                    marker="period-summary",
                    template_kind=template_kind,
                )

        for notice in threshold_notices or []:
            self._add_threshold(
                claims, notice, events, snapshots_by_id, players, match_id
            )

        errors = contracts.check_claims(claims, events, snapshot_docs or None)
        if errors:
            raise ContractViolation("claims", errors)
        return claims

    def _add_threshold(
        self,
        claims: list[dict],
        notice: dict,
        events: list[dict],
        snapshots: dict[str, dict],
        players: dict[str, dict],
        match_id: str,
    ) -> None:
        required = {
            "type",
            "match_id",
            "seq",
            "match_time_ms",
            "player_id",
            "metric",
            "snapshot_metric",
            "threshold",
            "observed",
            "snapshot_id",
        }
        if set(notice) != required or notice["type"] != "threshold":
            return
        if notice["match_id"] != match_id or notice["player_id"] not in players:
            return
        if (
            notice["snapshot_metric"] not in {"top_speed_kmh", "distance_km"}
            or notice["observed"] < notice["threshold"]
        ):
            return
        seq = notice["seq"]
        if not isinstance(seq, int) or isinstance(seq, bool) or not 1 <= seq <= len(events):
            return
        snapshot = snapshots.get(notice["snapshot_id"])
        if snapshot is None or snapshot["as_of_seq"] != seq or snapshot["match_id"] != match_id:
            return
        subject = _entity("player", notice["player_id"])
        entity = next(
            (item for item in snapshot["entities"] if item["subject"] == subject), None
        )
        if entity is None or entity["metrics"].get(notice["snapshot_metric"]) != notice["observed"]:
            return
        template_kind = (
            "threshold_speed"
            if notice["snapshot_metric"] == "top_speed_kmh"
            else "threshold_distance"
        )
        values = {
            "player": players[notice["player_id"]]["name"],
            "observed": notice["observed"],
        }
        claim = {
            "schema_version": SCHEMA_VERSION,
            "claim_id": self.ids.allocate("claim", match_id),
            "match_id": match_id,
            "as_of_seq": seq,
            "produced_by": {
                "agent": "analyst",
                "run_id": _run_id("analyst", match_id, seq, notice["snapshot_id"]),
                "agent_version": self.agent_version,
            },
            "assertion": {
                "kind": "metric_value",
                "subject": subject,
                "metric": notice["snapshot_metric"],
                "window": copy.deepcopy(snapshot["window"]),
                "op": "eq",
                "value": notice["observed"],
            },
            "evidence": [
                {
                    "kind": "metric_snapshot",
                    "snapshot_id": notice["snapshot_id"],
                    "as_of_seq": seq,
                    "role": "primary",
                }
            ],
            "depends_on": [],
            "renderings": renderings(template_kind, values),
            "salience": 0.62,
        }
        errors = contracts.validate_claim(claim)
        if errors:
            raise ContractViolation("claims", errors)
        claims.append(claim)
