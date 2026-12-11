"""Roster facts extracted from the event stream for deterministic text checks."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Roster:
    """Shirt numbers and proper names the renderer is allowed to mention."""

    shirt_numbers: frozenset[str]
    names: tuple[str, ...]

    def name_references(self, text: str) -> frozenset[str]:
        """Roster names (or their distinctive tokens) that occur in text."""
        folded = text.casefold()
        found: set[str] = set()
        for name in self.names:
            if name.casefold() in folded:
                found.add(name)
                continue
            for token in name.split():
                if len(token) >= 4 and token.casefold() in folded:
                    found.add(token)
        return frozenset(found)

    def translation_name_drift(self, english: str, translated: str) -> str | None:
        """Return the first roster name the translation drops, if any."""
        required = self.name_references(english)
        present = self.name_references(translated)
        missing = sorted(required - present)
        if missing:
            return f"translation drops the name {missing[0]!r}"
        return None


EMPTY_ROSTER = Roster(frozenset(), ())


def roster_from_events(events: list[Mapping]) -> Roster:
    """Collect team names, player names and shirt numbers from match metadata."""
    shirts: set[str] = set()
    names: set[str] = set()
    for event in events:
        if event.get("type") != "match_metadata":
            continue
        payload = event.get("payload", {})
        for team in payload.get("teams", []):
            for key in ("name", "short_name"):
                if team.get(key):
                    names.add(team[key])
        for player in payload.get("players", []):
            if player.get("name"):
                names.add(player["name"])
            shirt = player.get("shirt_number")
            if isinstance(shirt, int) and not isinstance(shirt, bool):
                shirts.add(str(shirt))
    return Roster(frozenset(shirts), tuple(sorted(names)))
