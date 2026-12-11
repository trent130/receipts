"""Recap Editor: chooses and orders verified claims, then joins their renderings.

The model picks sections and claim ids; code assembles ``text`` (the contract
requires it to be exactly the cited renderings joined by spaces), allocates ids and
validates the recap with ``check_recap`` before anything is stored. Recap-level
statements are proposed as claims produced by ``recap_editor`` and must pass the
Verifier before they can be used.
"""

from __future__ import annotations

import copy
import json

import validate as contracts

from receipts_common.bus import EventBus
from receipts_common.io import ContractViolation, ValidatingWriter
from receipts_common.llm import LLMClient
from receipts_common.store import DocumentStore

from .ids import ClaimIdAllocator
from .recovery import CircuitBreaker
from .schemas import RECAP_SCHEMA
from .verifier import Verifier, assert_verdict_ownership

RECAP_SYSTEM_PROMPT = """You are the Receipts Recap Editor.
Choose and order sections for a match recap, using only the key moments supplied.
Every claim id must be one of the key moments, each id may appear once, and each
section needs 1 to 4 claim ids. Headings: result, turning_point, standout_player,
tactical_story, numbers. Do not write prose: the system joins the claims' renderings.
Return only JSON matching {sections: [{heading, claim_ids}]}."""

HEADINGS = ("result", "turning_point", "standout_player", "tactical_story", "numbers")


class RecapEditor:
    def __init__(
        self,
        store: DocumentStore,
        client: LLMClient,
        bus: EventBus,
        *,
        ids: ClaimIdAllocator | None = None,
        agent_version: str = "0.1.0",
        breaker: CircuitBreaker | None = None,
    ) -> None:
        self.store = store
        self.client = client
        self.bus = bus
        self.ids = ids or ClaimIdAllocator()
        self.agent_version = agent_version
        self.breaker = breaker
        self.writer = ValidatingWriter()
        self.calls: list[dict] = []

    # ------------------------------------------------------------------ tools
    def get_match_state(self, state: dict) -> dict:
        errors = contracts.validate_match_state(state)
        if errors:
            raise ContractViolation("matchstate", errors)
        return copy.deepcopy(state)

    def get_claim(self, claim_id: str) -> dict | None:
        for claim in self.store.list_documents("claims"):
            if claim["claim_id"] == claim_id:
                return copy.deepcopy(claim)
        return None

    def propose_recap(
        self,
        sections: list[dict],
        *,
        state: dict,
        events: list[dict],
        claims: list[dict],
        verdicts: list[dict],
        profiles: list[dict] | None = None,
        lang: str = "en",
        profile_id: str | None = None,
    ) -> tuple[dict | None, list[str]]:
        """Assemble and validate a recap; returns (recap, errors)."""
        state = self.get_match_state(state)
        if state["status"] not in {"half_time", "full_time"}:
            return None, [f"state: a recap needs a break or full time, not {state['status']}"]
        by_id = {claim["claim_id"]: claim for claim in claims}
        allowed = {moment["claim_id"] for moment in state["key_moments"]}
        used: set[str] = set()
        assembled: list[dict] = []
        errors: list[str] = []
        for index, section in enumerate(sections, start=1):
            if set(section) != {"heading", "claim_ids"}:
                errors.append(f"section {index}: only heading and claim_ids are allowed")
                continue
            if section["heading"] not in HEADINGS:
                errors.append(f"section {index}: unknown heading {section['heading']!r}")
                continue
            parts = []
            for claim_id in section["claim_ids"]:
                if claim_id in used:
                    errors.append(f"section {index}: {claim_id} is used twice")
                used.add(claim_id)
                if claim_id not in allowed:
                    errors.append(f"section {index}: {claim_id} is not a key moment")
                    continue
                claim = by_id.get(claim_id)
                if claim is None:
                    errors.append(f"section {index}: unknown claim {claim_id}")
                    continue
                rendering = next(
                    (r for r in claim["renderings"] if r["lang"] == lang), None
                )
                if rendering is None:
                    errors.append(f"section {index}: {claim_id} has no {lang} rendering")
                    continue
                parts.append(rendering["text"])
            if len(parts) == len(section["claim_ids"]):
                assembled.append(
                    {
                        "heading": section["heading"],
                        "claim_ids": list(section["claim_ids"]),
                        "text": " ".join(parts),
                    }
                )
        if not assembled:
            return None, errors or ["recap: no usable section"]
        recap = {
            "schema_version": "1.0.0",
            "recap_id": self.ids.allocate("recap", state["match_id"]),
            "match_id": state["match_id"],
            "kind": state["status"],
            "as_of_seq": state["as_of_seq"],
            "lang": lang,
            "sections": assembled,
        }
        if profile_id is not None:
            recap["profile_id"] = profile_id
        errors += contracts.validate_recap(recap)
        if not errors:
            errors += contracts.check_recap(
                recap, claims, verdicts, events, state, profiles
            )
        return (recap if not errors else None), errors

    # ------------------------------------------------------------------ LLM loop
    def build(
        self,
        state: dict,
        *,
        events: list[dict],
        profiles: list[dict] | None = None,
        lang: str = "en",
        profile_id: str | None = None,
        max_attempts: int = 2,
    ) -> dict | None:
        state = self.get_match_state(state)
        self._seed_ids(state["match_id"])
        claims = self.store.list_documents("claims", state["match_id"])
        verdicts = self.store.list_documents("verdicts", state["match_id"])
        moments = []
        for moment in state["key_moments"]:
            claim = next(
                (c for c in claims if c["claim_id"] == moment["claim_id"]), None
            )
            if claim is None:
                continue
            rendering = next((r for r in claim["renderings"] if r["lang"] == lang), None)
            moments.append(
                {
                    "claim_id": claim["claim_id"],
                    "rank": moment["rank"],
                    "assertion": claim["assertion"],
                    "text": rendering["text"] if rendering else None,
                }
            )
        messages = [
            {"role": "system", "content": RECAP_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "state": state,
                        "key_moments": moments,
                        "lang": lang,
                        "profile_id": profile_id,
                    },
                    sort_keys=True,
                    ensure_ascii=False,
                ),
            },
        ]
        for _ in range(max_attempts):
            self.calls.append({"lang": lang})
            if self.breaker is not None:
                response = self.breaker.call(
                    self.client.complete_json, "recap_editor", RECAP_SCHEMA, messages
                )
            else:
                response = self.client.complete_json(
                    "recap_editor", RECAP_SCHEMA, messages
                )
            recap, errors = self.propose_recap(
                response["sections"],
                state=state,
                events=events,
                claims=claims,
                verdicts=verdicts,
                profiles=profiles,
                lang=lang,
                profile_id=profile_id,
            )
            if recap is not None:
                return recap
            messages.append(
                {
                    "role": "assistant",
                    "content": json.dumps(response, sort_keys=True, ensure_ascii=False),
                }
            )
            messages.append(
                {
                    "role": "user",
                    "content": json.dumps(
                        {"ok": False, "errors": errors}, sort_keys=True, ensure_ascii=False
                    ),
                }
            )
        return None

    def _seed_ids(self, match_id: str) -> None:
        for kind, key in (("claim", "claim_id"), ("verdict", "verdict_id"), ("recap", "recap_id")):
            collection = {"claim": "claims", "verdict": "verdicts", "recap": "recaps"}[kind]
            for document in self.store.list_documents(collection, match_id):
                self.ids.observe(kind, match_id, document[key])

    # ------------------------------------------------------------------ claims
    def propose_claim(
        self,
        proposal: dict,
        *,
        verifier: Verifier,
        events: list[dict],
        snapshots: list[dict],
        attempt: int = 1,
    ) -> dict | None:
        """Propose a recap-level statement; it is usable only after the Verifier accepts it."""
        required = {"assertion", "evidence", "draft_rendering", "salience", "as_of_seq"}
        if not isinstance(proposal, dict) or not required <= set(proposal):
            raise ValueError(f"proposal needs {sorted(required)}")
        if not 1 <= proposal["as_of_seq"] <= len(events):
            raise ValueError("as_of_seq must be inside the stream")
        match_id = events[0]["match_id"]
        self._seed_ids(match_id)
        claim = {
            "schema_version": "1.0.0",
            "claim_id": "cl_0000000",
            "match_id": match_id,
            "as_of_seq": proposal["as_of_seq"],
            "produced_by": {
                "agent": "recap_editor",
                "run_id": "run_recap001",
                "agent_version": self.agent_version,
            },
            "assertion": copy.deepcopy(proposal["assertion"]),
            "evidence": copy.deepcopy(proposal["evidence"]),
            "depends_on": [],
            "renderings": [
                {
                    "lang": "en",
                    "text": proposal["draft_rendering"],
                    "origin": "authored",
                    "human_reviewed": False,
                }
            ],
            "salience": max(0.0, min(1.0, float(proposal["salience"]))),
        }
        errors = contracts.validate_claim(claim)
        if errors:
            raise ContractViolation("claims", errors)
        fingerprint = json.dumps(
            {
                "match_id": match_id,
                "as_of_seq": claim["as_of_seq"],
                "assertion": claim["assertion"],
                "evidence": claim["evidence"],
                "agent": claim["produced_by"]["agent"],
            },
            sort_keys=True,
        )
        for stored in self.store.list_documents("claims", match_id):
            if stored["produced_by"]["agent"] != "recap_editor":
                continue
            stored_fingerprint = json.dumps(
                {
                    "match_id": stored["match_id"],
                    "as_of_seq": stored["as_of_seq"],
                    "assertion": stored["assertion"],
                    "evidence": stored["evidence"],
                    "agent": stored["produced_by"]["agent"],
                },
                sort_keys=True,
            )
            if stored_fingerprint != fingerprint:
                continue
            latest = self.store.latest_verdict(stored["claim_id"])
            return stored if latest is not None and latest["status"] == "verified" else None
        claim["claim_id"] = self.ids.allocate("claim", match_id)
        verdict = verifier.verify(
            claim, attempt=attempt, events=events, snapshots=snapshots
        )
        errors = contracts.validate_verdict(verdict)
        if errors:
            raise ContractViolation("verdicts", errors)
        assert_verdict_ownership(claim, verdict)
        if verdict["status"] != "verified":
            return None
        self.writer.append(self.store, "claims", claim)
        self.writer.publish(self.bus, "claims", match_id, claim)
        self.writer.append(self.store, "verdicts", verdict)
        self.writer.publish(self.bus, "verdicts", match_id, verdict)
        return claim
