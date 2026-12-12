"""Fixture-mode world: load, validate and index the frozen contract examples.

The API never trusts a document it reads. Every upstream document is validated
against the contracts at the boundary (``validate_document``) and the whole
example run is cross-checked with the semantic validator before a single byte is
served. A broken fixture is a startup error, never something repaired silently.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import validate as contracts
from receipts_common import jsonio
from receipts_common.io import validate_document

REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_FIXTURE_DIR = REPO_ROOT / "contracts" / "examples" / "valid"


class FixtureError(RuntimeError):
    """The fixture set is missing or violates the contracts."""


def read_json(path: Path) -> Any:
    return jsonio.load_file(path)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        jsonio.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def latest_verdicts(verdicts: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The latest verdict per claim: highest attempt, then highest verdict id."""
    latest: dict[str, dict[str, Any]] = {}
    for verdict in verdicts:
        current = latest.get(verdict["claim_id"])
        key = (verdict["attempt"], verdict["verdict_id"])
        if current is None or key > (current["attempt"], current["verdict_id"]):
            latest[verdict["claim_id"]] = verdict
    return latest


@dataclass
class FixtureWorld:
    """One validated match, indexed for the read-only API views."""

    fixture_dir: Path
    events: list[dict[str, Any]]
    claims: list[dict[str, Any]]
    verdicts: list[dict[str, Any]]
    overlays: list[dict[str, Any]]
    snapshots: list[dict[str, Any]]
    profiles: list[dict[str, Any]]
    match_state: dict[str, Any]
    recap: dict[str, Any]
    _claims_by_id: dict[str, dict[str, Any]] = field(init=False, repr=False)
    _latest: dict[str, dict[str, Any]] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._claims_by_id = {c["claim_id"]: c for c in self.claims}
        self._latest = latest_verdicts(self.verdicts)

    @property
    def match_id(self) -> str:
        return self.events[0]["match_id"]

    @property
    def metadata(self) -> dict[str, Any]:
        return self.events[0]["payload"]

    @property
    def teams(self) -> list[dict[str, Any]]:
        return self.metadata["teams"]

    @property
    def roster(self) -> list[dict[str, Any]]:
        return self.metadata["players"]

    @property
    def duration_ms(self) -> int:
        return max(e["match_time_ms"] for e in self.events)

    def claim(self, claim_id: str) -> dict[str, Any] | None:
        return self._claims_by_id.get(claim_id)

    def latest_verdict(self, claim_id: str) -> dict[str, Any] | None:
        return self._latest.get(claim_id)

    def is_verified(self, claim_id: str) -> bool:
        """Fail closed: only a verified *latest* verdict makes a claim usable."""
        verdict = self._latest.get(claim_id)
        return verdict is not None and verdict["status"] == "verified"

    def superseded_ids(self) -> set[str]:
        return {c["supersedes"] for c in self.claims if "supersedes" in c}

    def verdicts_for(self, claim_id: str) -> list[dict[str, Any]]:
        return sorted(
            (v for v in self.verdicts if v["claim_id"] == claim_id),
            key=lambda v: (v["attempt"], v["verdict_id"]),
        )

    def tracking_frames(self) -> list[dict[str, Any]]:
        return [e for e in self.events if e["type"] == "tracking_frame"]


def load_world(fixture_dir: str | Path | None = None) -> FixtureWorld:
    """Load the example run and validate every document at the boundary."""
    directory = Path(fixture_dir) if fixture_dir is not None else DEFAULT_FIXTURE_DIR
    required = {
        "match_stream.jsonl": read_jsonl,
        "claims.json": read_json,
        "verdicts.json": read_json,
        "overlays.jsonl": read_jsonl,
        "snapshots.json": read_json,
        "profiles.json": read_json,
        "match_state.json": read_json,
        "recap.json": read_json,
    }
    missing = [name for name in required if not (directory / name).is_file()]
    if missing:
        raise FixtureError(
            f"fixture directory {directory} is missing: {', '.join(sorted(missing))}"
        )
    docs = {name: reader(directory / name) for name, reader in required.items()}

    events = docs["match_stream.jsonl"]
    if not events:
        raise FixtureError(f"fixture {directory} has an empty match stream")
    if events[0].get("type") != "match_metadata":
        raise FixtureError(f"fixture {directory} does not start with a match_metadata event")
    claims = docs["claims.json"]
    verdicts = docs["verdicts.json"]
    overlays = docs["overlays.jsonl"]
    snapshots = docs["snapshots.json"]
    profiles = docs["profiles.json"]
    state = docs["match_state.json"]
    recap = docs["recap.json"]

    # Schema validation at the boundary; raises ContractViolation with a path.
    for event in events:
        validate_document("events", event)
    for claim in claims:
        validate_document("claims", claim)
    for verdict in verdicts:
        validate_document("verdicts", verdict)
    for overlay in overlays:
        validate_document("overlays", overlay)
    for snapshot in snapshots:
        validate_document("snapshots", snapshot)
    for profile in profiles:
        validate_document("profiles", profile)
    validate_document("matchstate", state)
    validate_document("recaps", recap)

    errors = contracts.validate_all(
        events,
        claims=claims,
        verdicts=verdicts,
        overlays=overlays,
        require_reviewed=True,
        snapshots=snapshots,
        profiles=profiles,
        state=state,
        recap=recap,
    )
    if errors:
        details = "\n".join(f"  - {e}" for e in errors[:20])
        raise FixtureError(f"fixture {directory} violates the contracts:\n{details}")

    return FixtureWorld(
        fixture_dir=directory,
        events=events,
        claims=claims,
        verdicts=verdicts,
        overlays=overlays,
        snapshots=snapshots,
        profiles=profiles,
        match_state=state,
        recap=recap,
    )
