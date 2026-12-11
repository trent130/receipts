"""Shared fixture loaders and synthetic-stream builders for the agents lane tests."""

from __future__ import annotations

import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
VALID = ROOT / "contracts" / "examples" / "valid"


def load_json(name: str):
    return json.loads((VALID / name).read_text(encoding="utf-8"))


def load_events() -> list[dict]:
    return [
        json.loads(line)
        for line in (VALID / "match_stream.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def load_snapshots() -> list[dict]:
    return load_json("snapshots.json")


def metadata() -> dict:
    return copy.deepcopy(load_events()[0])


def _envelope(seq: int, event_type: str, match_time_ms: int, payload: dict) -> dict:
    first = load_events()[0]
    return {
        "schema_version": first["schema_version"],
        "event_id": f"ev_{seq:07d}",
        "match_id": first["match_id"],
        "seq": seq,
        "type": event_type,
        "period": 1,
        "match_time_ms": match_time_ms,
        "payload": payload,
    }


def period_start(seq: int = 2) -> dict:
    event = _envelope(seq, "period_start", 0, {"home_attacking_towards": "+x"})
    return event


def shot(
    seq: int,
    *,
    team_id: str,
    player_id: str,
    match_time_ms: int,
    outcome: str = "saved",
    xg: float = 0.31,
    possession_id: str = "pos_00001",
) -> dict:
    event = _envelope(
        seq,
        "shot",
        match_time_ms,
        {
            "outcome": outcome,
            "body_part": "foot",
            "situation": "open_play",
            "xg": xg,
            "xg_model": "synthetic.v1",
            "ball_speed_kmh": 80.0,
            "target": None,
            "goalkeeper_id": None,
            "assist_event_id": None,
        },
    )
    event.update(
        {
            "team_id": team_id,
            "player_id": player_id,
            "location": {"x": 80.0, "y": 34.0},
            "possession_id": possession_id,
        }
    )
    return event


def possession_change(
    seq: int, *, team_id: str, match_time_ms: int, cause: str = "kick_off"
) -> dict:
    event = _envelope(
        seq,
        "possession_change",
        match_time_ms,
        {"cause": cause, "previous_team_id": None},
    )
    event["team_id"] = team_id
    event["possession_id"] = "pos_00001"
    return event


def period_end(seq: int, match_time_ms: int, *, is_final: bool = False) -> dict:
    return _envelope(
        seq, "period_end", match_time_ms, {"added_time_ms": 0, "is_final": is_final}
    )


def build_stream(events: list[dict]) -> list[dict]:
    """Metadata + period start + the supplied events re-sequenced after them."""
    stream = [metadata(), period_start()]
    for offset, event in enumerate(events, start=3):
        event = copy.deepcopy(event)
        event["seq"] = offset
        event["event_id"] = f"ev_{offset:07d}"
        stream.append(event)
    return stream


class FixedNarrator:
    """Deterministic stand-in for the Narrator agent that records rewrite requests."""

    def __init__(self, ids, texts: list[str]):
        self.ids = ids
        self.texts = iter(texts)
        self.calls = []

    def rewrite(self, claim, verdict, *, mode="broadcaster"):
        self.calls.append((claim["claim_id"], verdict["rewrite_hint"], mode))
        revised = copy.deepcopy(claim)
        revised["claim_id"] = self.ids.allocate("claim", claim["match_id"])
        revised["produced_by"] = {
            "agent": "narrator",
            "run_id": f"run_rewrite{len(self.calls):02d}",
            "agent_version": "0.1.0",
        }
        revised["renderings"] = [
            {
                "lang": "en",
                "text": next(self.texts),
                "origin": "authored",
                "human_reviewed": False,
            }
        ]
        revised["supersedes"] = claim["claim_id"]
        return revised


def team_id(side: str = "home") -> str:
    teams = load_events()[0]["payload"]["teams"]
    return next(team["team_id"] for team in teams if team["side"] == side)


def player_id(team: str | None = None, *, starter_index: int = 0) -> str:
    roster = load_events()[0]["payload"]["players"]
    candidates = [p for p in roster if p["starter"] and (team is None or p["team_id"] == team)]
    return candidates[starter_index]["player_id"]
