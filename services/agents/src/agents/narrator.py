"""LLM-backed English narration; code owns claim identity and semantics."""

from __future__ import annotations

import copy
import json

import validate as contracts

from receipts_common.io import ContractViolation
from receipts_common.llm import LLMClient

from .ids import ClaimIdAllocator
from .schemas import NARRATOR_SCHEMA

SYSTEM_PROMPT = """You are the Receipts Narrator.
Write one English sentence that conveys exactly the supplied assertion.
Do not add facts, opinions, causal detail, names, numbers, or comparisons absent from the
assertion and evidence. Follow failure_codes and rewrite_hint when present.
Return only JSON matching {text: string}; the text must be at most 400 characters."""


class Narrator:
    def __init__(
        self,
        client: LLMClient,
        *,
        ids: ClaimIdAllocator | None = None,
        agent_version: str = "0.1.0",
    ) -> None:
        self.client = client
        self.ids = ids or ClaimIdAllocator()
        self.agent_version = agent_version
        self.calls: list[dict] = []

    def rewrite(self, claim: dict, verdict: dict, *, mode: str = "broadcaster") -> dict:
        request = {
            "mode": mode,
            "assertion": claim["assertion"],
            "evidence": claim["evidence"],
            "depends_on": claim["depends_on"],
            "failure_codes": verdict.get("failure_codes", []),
            "failed_checks": [
                check for check in verdict.get("checks", []) if check["status"] == "fail"
            ],
            "rewrite_hint": verdict.get("rewrite_hint"),
        }
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": json.dumps(request, sort_keys=True, ensure_ascii=False),
            },
        ]
        response = self.client.complete_json("narrator", NARRATOR_SCHEMA, messages)
        self.calls.append(request)
        revised = copy.deepcopy(claim)
        revised["claim_id"] = self.ids.allocate("claim", claim["match_id"])
        revised["supersedes"] = claim["claim_id"]
        revised["produced_by"] = {
            "agent": "narrator",
            "run_id": f"run_narrator{len(self.calls):03d}",
            "agent_version": self.agent_version,
        }
        revised["renderings"] = [
            {
                "lang": "en",
                "text": response["text"],
                "origin": "authored",
                "human_reviewed": False,
            }
        ]
        errors = contracts.validate_claim(revised)
        if errors:
            raise ContractViolation("claims", errors)
        return revised

