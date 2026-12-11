"""Read-only stream, roster, and sibling-claim context used by mutators."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class EvalContext:
    events: list[dict]
    siblings: list[dict] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.events:
            raise ValueError("eval context requires a non-empty event stream")
        if not self.events[0].get("payload", {}).get("teams"):
            raise ValueError("the first event must carry match metadata")

    @property
    def match_id(self) -> str:
        return self.events[0]["match_id"]

    @property
    def teams(self) -> list[dict]:
        return self.events[0]["payload"]["teams"]

    @property
    def players(self) -> list[dict]:
        return self.events[0]["payload"]["players"]

    def player(self, player_id: str) -> dict | None:
        return next((item for item in self.players if item["player_id"] == player_id), None)

    def team(self, team_id: str) -> dict | None:
        return next((item for item in self.teams if item["team_id"] == team_id), None)

    def event_by_id(self, event_id: str) -> dict | None:
        return next((item for item in self.events if item["event_id"] == event_id), None)

    def events_of_type(self, event_type: str) -> list[dict]:
        return [item for item in self.events if item.get("type") == event_type]

    def sibling(self, claim_id: str) -> dict | None:
        return next((item for item in self.siblings if item["claim_id"] == claim_id), None)
