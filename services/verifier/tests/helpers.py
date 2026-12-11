from __future__ import annotations

import json
from collections import deque
from typing import Any

from receipts_common.llm.client import LLMClient


class FixtureProvider:
    """Replay-shaped provider for tests that classifies the verifier's JSON prompt."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def complete_json(self, role, model, schema, messages, timeout):
        self.calls.append(
            {
                "role": role,
                "model": model,
                "schema": schema,
                "messages": messages,
                "timeout": timeout,
            }
        )
        payload = json.loads(messages[-1]["content"])
        rendering = payload.get("rendering")
        if isinstance(rendering, str):
            rendered = rendering.lower()
        elif isinstance(rendering, dict):
            rendered = rendering.get("text", "").lower()
        else:
            rendered = payload.get("translated", "").lower()
        if schema["$id"].endswith(":entailment:v1"):
            adds = "best of the half" in rendered or "forced the mistake" in rendered
            if payload["assertion"]["kind"] == "causal_explanation":
                adds = "forced the mistake" in rendered
                if "set up the tackle" in rendered:
                    adds = False
            contradict = False
            return {
                "entails": not adds,
                "adds_unsupported_detail": adds,
                "contradicts": contradict,
                "reason": "fixture classification",
            }
        if schema["$id"].endswith(":translation:v1"):
            return {"faithful": True, "reason": "fixture translation"}
        raise AssertionError(f"unexpected schema {schema}")


class SequenceProvider:
    def __init__(self, responses: list[Any]) -> None:
        self.responses = deque(responses)
        self.calls = 0

    def complete_json(self, role, model, schema, messages, timeout):
        self.calls += 1
        response = self.responses.popleft()
        if isinstance(response, BaseException):
            raise response
        return response


def fixture_llm(provider=None, *, max_attempts: int = 1) -> LLMClient:
    return LLMClient(
        mode="live",
        provider=provider or FixtureProvider(),
        models={"judge": "fixture-judge", "narrator": "fixture-narrator"},
        max_attempts=max_attempts,
        timeout_seconds=1,
        backoff_seconds=0,
    )
