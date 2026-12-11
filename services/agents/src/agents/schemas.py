"""Small structured-output schemas supplied to the cassette-capable LLM client."""

NARRATOR_SCHEMA = {
    "$id": "urn:receipts:agent:narrator",
    "type": "object",
    "properties": {"text": {"type": "string", "minLength": 1, "maxLength": 400}},
    "required": ["text"],
    "additionalProperties": False,
}

TRANSLATOR_SCHEMA = {
    "$id": "urn:receipts:agent:translator",
    "type": "object",
    "properties": {"text": {"type": "string", "minLength": 1, "maxLength": 400}},
    "required": ["text"],
    "additionalProperties": False,
}

INSIGHT_ACTION_SCHEMA = {
    "$id": "urn:receipts:agent:insight-action",
    "type": "object",
    "properties": {
        "action": {
            "enum": [
                "get_snapshot",
                "list_events",
                "causal_pattern_matches",
                "propose_claim",
                "finish",
            ]
        },
        "arguments": {"type": "object"},
    },
    "required": ["action", "arguments"],
    "additionalProperties": False,
}

RECAP_SCHEMA = {
    "$id": "urn:receipts:agent:recap-editor",
    "type": "object",
    "properties": {
        "sections": {
            "type": "array",
            "minItems": 1,
            "maxItems": 6,
            "items": {
                "type": "object",
                "properties": {
                    "heading": {
                        "enum": [
                            "result",
                            "turning_point",
                            "standout_player",
                            "tactical_story",
                            "numbers",
                        ]
                    },
                    "claim_ids": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": 4,
                        "uniqueItems": True,
                        "items": {"type": "string", "pattern": "^cl_[0-9]{7}$"},
                    },
                },
                "required": ["heading", "claim_ids"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["sections"],
    "additionalProperties": False,
}

