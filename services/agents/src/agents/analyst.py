"""Insight Analyst tools with proposal validation and strict as-of boundaries."""

from __future__ import annotations

import copy
import json

import validate as contracts

from receipts_common.io import ContractViolation
from receipts_common.llm import LLMClient
from receipts_common.store import DocumentStore

from .ids import ClaimIdAllocator
from .schemas import INSIGHT_ACTION_SCHEMA

INSIGHT_SYSTEM_PROMPT = """You are the Receipts Insight Analyst.
You find what matters beyond deterministic rules, using only the tools you are given.
Assertion vocabulary: event_occurred, metric_value, metric_comparison, metric_trend,
causal_explanation. Every claim is about data at or before as_of_seq; never propose a
window or evidence newer than as_of_seq. Never invent facts, players, teams or numbers:
every assertion and evidence item must come from a tool result.
Emit causal_explanation only when causal_pattern_matches returns a matching pattern and
both endpoint claims are registered.
Reply with one JSON action: {action: <tool>, arguments: {...}}.
When you have proposed a claim, or nothing else is worth proposing, use finish."""


class InsightAnalyst:
    def __init__(
        self,
        store: DocumentStore,
        *,
        ids: ClaimIdAllocator | None = None,
        run_id: str = "run_insight001",
        agent_version: str = "0.1.0",
    ) -> None:
        self.store = store
        self.ids = ids or ClaimIdAllocator()
        self.run_id = run_id
        self.agent_version = agent_version
        self.events: list[dict] = []
        self.snapshots: list[dict] = []
        self._claims: dict[str, dict] = {}

    def ingest(self, events: list[dict], snapshots: list[dict]) -> None:
        if not events:
            raise ValueError("events cannot be empty")
        for event in events:
            errors = contracts.validate_event(event)
            if errors:
                raise ContractViolation("events", errors)
        for snapshot in snapshots:
            errors = contracts.validate_snapshot(snapshot)
            if errors:
                raise ContractViolation("snapshots", errors)
        self.events = copy.deepcopy(events)
        self.snapshots = copy.deepcopy(snapshots)

    def register_claim(self, claim: dict) -> None:
        self._claims[claim["claim_id"]] = copy.deepcopy(claim)

    def get_snapshot(
        self,
        *,
        window: dict,
        subjects: list[str],
        metrics: list[str],
        as_of_seq: int,
    ) -> list[dict]:
        self._check_as_of(as_of_seq)
        wanted = set(subjects)
        metric_set = set(metrics)
        rows = []
        for snapshot in self.snapshots:
            if snapshot["as_of_seq"] != as_of_seq or snapshot["window"] != window:
                continue
            for entity in snapshot["entities"]:
                if entity["subject"]["entity_id"] not in wanted:
                    continue
                values = {
                    key: value
                    for key, value in entity["metrics"].items()
                    if key in metric_set
                }
                if values:
                    rows.append(
                        {
                            "snapshot_id": snapshot["snapshot_id"],
                            "subject": copy.deepcopy(entity["subject"]),
                            "metrics": values,
                        }
                    )
        return rows

    def list_events(
        self, *, types: list[str], window: dict, as_of_seq: int
    ) -> list[dict]:
        self._check_as_of(as_of_seq)
        return [
            copy.deepcopy(event)
            for event in self.events[:as_of_seq]
            if event["type"] in set(types)
            and window["from_ms"] <= event["match_time_ms"] <= window["to_ms"]
        ]

    def causal_pattern_matches(self, *, window: dict, as_of_seq: int) -> list[dict]:
        self._check_as_of(as_of_seq)
        pressure_events = [
            event
            for event in self.events[:as_of_seq]
            if event["type"] == "pressure"
            and event["payload"].get("forced_turnover") is True
            and window["from_ms"] <= event["match_time_ms"] <= window["to_ms"]
        ]
        possession_events = [
            event
            for event in self.events[:as_of_seq]
            if event["type"] == "possession_change"
            and event["payload"].get("cause") == "tackle"
            and window["from_ms"] <= event["match_time_ms"] <= window["to_ms"]
        ]
        matches = []
        for pressure in pressure_events:
            for possession in possession_events:
                if pressure["seq"] < possession["seq"] and pressure["match_time_ms"] <= possession[
                    "match_time_ms"
                ]:
                    matches.append(
                        {
                            "cause_claim_id": None,
                            "effect_claim_id": None,
                            "cause_event_id": pressure["event_id"],
                            "effect_event_id": possession["event_id"],
                            "pattern": "forced_turnover_to_possession_change",
                        }
                    )
        return matches

    def propose_claim(self, proposal: dict) -> dict:
        required = {
            "assertion",
            "evidence",
            "draft_rendering",
            "salience",
            "as_of_seq",
        }
        if not isinstance(proposal, dict) or not required <= set(proposal):
            missing = (
                sorted(required - set(proposal)) if isinstance(proposal, dict) else ["<root>"]
            )
            return {"ok": False, "errors": [f"<root>: missing {item}" for item in missing]}
        as_of = proposal["as_of_seq"]
        if not isinstance(as_of, int) or isinstance(as_of, bool) or not 1 <= as_of <= len(
            self.events
        ):
            return {"ok": False, "errors": ["as_of_seq: outside the ingested stream"]}
        assertion = copy.deepcopy(proposal["assertion"])
        if assertion.get("kind") == "causal_explanation":
            matches = self.causal_pattern_matches(
                window={"from_ms": 0, "to_ms": self.events[as_of - 1]["match_time_ms"]},
                as_of_seq=as_of,
            )
            cause = assertion.get("cause_claim_id")
            effect = assertion.get("effect_claim_id")
            if not any(
                (
                    row["cause_claim_id"] is None
                    and row["effect_claim_id"] is None
                    and cause in self._claims
                    and effect in self._claims
                )
                for row in matches
            ):
                return {
                    "ok": False,
                    "errors": [
                        "assertion: causal proposal does not match a registered causal pattern"
                    ],
                }
            evidence = []
            depends_on = sorted({cause, effect})
        else:
            evidence = copy.deepcopy(proposal["evidence"])
            depends_on = []
        salience = proposal["salience"]
        if isinstance(salience, bool) or not isinstance(salience, (int, float)):
            return {"ok": False, "errors": ["salience: must be a number"]}
        claim = {
            "schema_version": "1.0.0",
            # Provisional id so an invalid proposal is rejected before it consumes one.
            "claim_id": "cl_0000000",
            "match_id": self.events[0]["match_id"],
            "as_of_seq": as_of,
            "produced_by": {
                "agent": "analyst",
                "run_id": self.run_id,
                "agent_version": self.agent_version,
            },
            "assertion": assertion,
            "evidence": evidence,
            "depends_on": depends_on,
            "renderings": [
                {
                    "lang": "en",
                    "text": proposal["draft_rendering"],
                    "origin": "authored",
                    "human_reviewed": False,
                }
            ],
            "salience": max(0.0, min(1.0, float(salience))),
        }
        errors = contracts.validate_claim(claim)
        if errors:
            return {"ok": False, "errors": errors}
        dependency_claims = []
        if assertion.get("kind") == "causal_explanation":
            for claim_id in depends_on:
                dependency = self._claims.get(claim_id)
                if dependency is None:
                    return {
                        "ok": False,
                        "errors": [f"{claim_id}: dependency claim is not registered"],
                    }
                dependency_claims.append(dependency)
            if not all(
                dependency.get("match_id") == self.events[0]["match_id"]
                and "evidence" in dependency
                for dependency in dependency_claims
            ):
                return {
                    "ok": False,
                    "errors": [
                        "assertion: registered causal pattern requires complete "
                        "dependency claims with evidence"
                    ],
                }
            cause = assertion.get("cause_claim_id")
            effect = assertion.get("effect_claim_id")
            if not any(
                row["cause_claim_id"] is None
                and row["effect_claim_id"] is None
                and cause in self._claims
                and effect in self._claims
                for row in matches
            ):
                return {
                    "ok": False,
                    "errors": [
                        "assertion: causal proposal does not match a registered causal pattern"
                    ],
                }
        # Every check passed: now the code (never the model) assigns the real id.
        claim["claim_id"] = self.ids.allocate("claim", self.events[0]["match_id"])
        return claim

    def run(
        self,
        client: LLMClient,
        task: str,
        *,
        as_of_seq: int,
        max_steps: int = 6,
    ) -> dict | None:
        """Let the model drive the tools until it proposes a valid claim or finishes.

        Invalid proposals are returned to the model with the schema errors instead
        of being raised, so it can correct itself; running out of steps fails closed.
        """
        self._check_as_of(as_of_seq)
        if max_steps < 1:
            raise ValueError("max_steps must be positive")
        messages = [
            {"role": "system", "content": INSIGHT_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": json.dumps(
                    {"task": task, "as_of_seq": as_of_seq}, sort_keys=True, ensure_ascii=False
                ),
            },
        ]
        for _ in range(max_steps):
            action = client.complete_json("analyst", INSIGHT_ACTION_SCHEMA, messages)
            messages.append(
                {
                    "role": "assistant",
                    "content": json.dumps(action, sort_keys=True, ensure_ascii=False),
                }
            )
            name, arguments = action["action"], action["arguments"]
            if name == "finish":
                return None
            if name == "propose_claim":
                result = self.propose_claim(arguments)
                if "claim_id" in result:
                    return result
                feedback: dict = {"ok": False, "errors": result["errors"]}
            else:
                try:
                    if name == "get_snapshot":
                        feedback = {
                            "ok": True,
                            "result": self.get_snapshot(as_of_seq=as_of_seq, **arguments),
                        }
                    elif name == "list_events":
                        feedback = {
                            "ok": True,
                            "result": self.list_events(as_of_seq=as_of_seq, **arguments),
                        }
                    elif name == "causal_pattern_matches":
                        feedback = {
                            "ok": True,
                            "result": self.causal_pattern_matches(
                                as_of_seq=as_of_seq, **arguments
                            ),
                        }
                    else:  # pragma: no cover - the schema enumerates the actions
                        feedback = {"ok": False, "errors": [f"unknown action {name}"]}
                except (TypeError, ValueError) as exc:
                    feedback = {"ok": False, "errors": [str(exc)]}
            messages.append(
                {
                    "role": "user",
                    "content": json.dumps(feedback, sort_keys=True, ensure_ascii=False),
                }
            )
        raise RuntimeError(f"Insight Analyst did not propose a claim within {max_steps} steps")

    def _check_as_of(self, as_of_seq: int) -> None:
        if (
            not isinstance(as_of_seq, int)
            or isinstance(as_of_seq, bool)
            or not 1 <= as_of_seq <= len(self.events)
        ):
            raise ValueError("as_of_seq must be an integer inside the ingested stream")
