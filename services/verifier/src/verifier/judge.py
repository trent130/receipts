"""Structured, cassette-capable LLM judge."""

from __future__ import annotations

import json
from typing import Any

from receipts_common.llm import LLMClient, LLMError

ENTAILMENT_SCHEMA = {
    "$id": "urn:receipts:verifier:entailment:v1",
    "type": "object",
    "properties": {
        "entails": {"type": "boolean"},
        "adds_unsupported_detail": {"type": "boolean"},
        "contradicts": {"type": "boolean"},
        "reason": {"type": "string", "maxLength": 300},
    },
    "required": ["entails", "adds_unsupported_detail", "contradicts", "reason"],
    "additionalProperties": False,
}

TRANSLATION_SCHEMA = {
    "$id": "urn:receipts:verifier:translation:v1",
    "type": "object",
    "properties": {"faithful": {"type": "boolean"}, "reason": {"type": "string", "maxLength": 300}},
    "required": ["faithful", "reason"],
    "additionalProperties": False,
}


class Judge:
    """Model boundary for wording checks.

    Temperature 0 is a deployment/provider setting: the shared LLM client has no
    temperature parameter yet (tracked as a cross-lane request). The judge always
    uses the ``judge`` role, which is a different deployment from the narrator.
    """

    def __init__(self, llm: LLMClient) -> None:
        if llm.models.get("judge") == llm.models.get("narrator"):
            raise ValueError("the judge must use a different deployment from the narrator")
        self.llm = llm

    @property
    def deployment(self) -> str | None:
        return self.llm.models.get("judge") or None

    def entailment(
        self,
        assertion: dict[str, Any],
        facts: dict[str, Any],
        rendering: dict[str, Any],
    ) -> dict[str, Any]:
        payload = {"assertion": assertion, "facts": facts, "rendering": rendering}
        messages = [
            {
                "role": "system",
                "content": "Check whether the rendering adds or contradicts details.",
            },
            {"role": "user", "content": json.dumps(payload, sort_keys=True, ensure_ascii=False)},
        ]
        return self.llm.complete_json("judge", ENTAILMENT_SCHEMA, messages)

    def translation(
        self,
        english: str,
        translated: str,
        lang: str,
    ) -> dict[str, Any]:
        payload = {
            "english": english,
            "translated": translated,
            "rendering": {"text": translated},
            "lang": lang,
        }
        messages = [
            {"role": "system", "content": "Check semantic translation fidelity."},
            {"role": "user", "content": json.dumps(payload, sort_keys=True, ensure_ascii=False)},
        ]
        return self.llm.complete_json("judge", TRANSLATION_SCHEMA, messages)


__all__ = ["Judge", "LLMError"]
