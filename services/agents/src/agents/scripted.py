"""Deterministic completion provider for offline record runs and acceptance.

It stands in for the model deployments: responses are a pure function of the
request (plus an optional per-role script). Nothing here needs network access, and
nothing invents names or numbers that the evidence does not support.
"""

from __future__ import annotations

import copy
from collections import deque

from receipts_common import jsonio


class ScriptedProvider:
    def __init__(self, script: dict[str, list] | None = None) -> None:
        self.script = {
            role: deque(responses) for role, responses in (script or {}).items()
        }
        self.calls: list[dict] = []

    def complete_json(self, role, model, schema, messages, timeout):
        self.calls.append(
            {"role": role, "messages": copy.deepcopy(messages), "schema": schema}
        )
        queued = self.script.get(role)
        if queued:
            response = queued.popleft()
            if isinstance(response, BaseException):
                raise response
            return response
        return self._default(role, messages)

    @staticmethod
    def _default(role: str, messages: list[dict]):
        request = jsonio.loads(messages[-1]["content"])
        if role == "narrator":
            return {"text": "The cited evidence supports this moment."}
        if role == "translator":
            return {"text": f"[{request['target_lang']}] {request['english_text']}"}
        if role == "recap_editor":
            moments = request.get("key_moments") or []
            if not moments:
                return {"sections": [{"heading": "result", "claim_ids": ["cl_0000000"]}]}
            return {
                "sections": [
                    {"heading": "result", "claim_ids": [moments[0]["claim_id"]]}
                ]
            }
        if role == "analyst":
            return {"action": "finish", "arguments": {}}
        raise RuntimeError(f"ScriptedProvider has no default for role {role!r}")
