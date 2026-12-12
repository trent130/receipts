"""Translator agent: append verified ``sw``/``fr`` renderings to a claim.

Translations are claim revisions (renderings only). A rejected translation is
retried and then omitted: it is never appended, and its verdict is kept out of the
audit ``verdicts`` store so a failed optional translation can never demote the
already-verified English claim.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from pathlib import Path

import validate as contracts

from receipts_common import jsonio
from receipts_common.bus import EventBus
from receipts_common.io import ContractViolation, ValidatingWriter
from receipts_common.llm import LLMClient
from receipts_common.store import DocumentStore

from .ids import ClaimIdAllocator
from .schemas import TRANSLATOR_SCHEMA
from .verifier import Verifier, assert_verdict_ownership

TRANSLATOR_SYSTEM_PROMPT = """You are the Receipts Translator.
Translate the English rendering of a football claim into the target language.
Use the supplied glossary for football terms. Keep every number, player name, team
name and shirt number exactly as written. Do not add facts, opinions or detail.
Return only JSON matching {text: string}, at most 400 characters."""


class GlossaryError(ValueError):
    """A glossary file is missing or malformed."""


@dataclass(slots=True)
class TranslationOutcome:
    claim: dict
    verdicts: list[dict] = field(default_factory=list)
    accepted: dict | None = None
    attempts: int = 0

    @property
    def omitted(self) -> bool:
        return self.accepted is None


def load_glossary(directory: str | Path, lang: str) -> dict:
    path = Path(directory) / f"glossary.{lang}.json"
    if not path.exists():
        raise GlossaryError(f"no glossary for language {lang!r} at {path}")
    document = jsonio.load_file(path)
    if not isinstance(document, dict) or document.get("lang") != lang:
        raise GlossaryError(f"{path}: lang must be {lang!r}")
    terms = document.get("terms")
    if not isinstance(terms, list) or not terms:
        raise GlossaryError(f"{path}: terms must be a non-empty list")
    seen: set[str] = set()
    for index, term in enumerate(terms):
        if (
            not isinstance(term, dict)
            or not isinstance(term.get("en"), str)
            or not term["en"]
            or not isinstance(term.get("translation"), str)
            or not term["translation"]
        ):
            raise GlossaryError(f"{path}: term {index} needs en and translation strings")
        if term["en"] in seen:
            raise GlossaryError(f"{path}: duplicate term {term['en']!r}")
        seen.add(term["en"])
    return document


class Translator:
    def __init__(
        self,
        client: LLMClient,
        store: DocumentStore,
        bus: EventBus,
        *,
        ids: ClaimIdAllocator | None = None,
        glossary_dir: str | Path = "config",
        max_attempts: int = 3,
        agent_version: str = "0.1.0",
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        self.client = client
        self.store = store
        self.bus = bus
        self.ids = ids or ClaimIdAllocator()
        self.glossary_dir = Path(glossary_dir)
        self.max_attempts = max_attempts
        self.agent_version = agent_version
        self.writer = ValidatingWriter()
        self.calls: list[dict] = []

    def translate(
        self,
        claim: dict,
        lang: str,
        *,
        verifier: Verifier,
        events: list[dict],
        snapshots: list[dict],
        attempt_offset: int = 0,
        breaker=None,
    ) -> TranslationOutcome:
        if lang == "en":
            raise ValueError("English is authored, not translated")
        errors = contracts.validate_claim(claim)
        if errors:
            raise ContractViolation("claims", errors)
        if any(rendering["lang"] == lang for rendering in claim["renderings"]):
            raise ValueError(f"claim {claim['claim_id']} already has a {lang} rendering")
        english = next(r for r in claim["renderings"] if r["lang"] == "en")
        glossary = load_glossary(self.glossary_dir, lang)
        messages = [
            {"role": "system", "content": TRANSLATOR_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "assertion": claim["assertion"],
                        "english_text": english["text"],
                        "target_lang": lang,
                        "glossary": glossary["terms"],
                    },
                    sort_keys=True,
                    ensure_ascii=False,
                ),
            },
        ]
        outcome = TranslationOutcome(claim=claim)
        for attempt in range(1, self.max_attempts + 1):
            self.calls.append({"lang": lang, "attempt": attempt})
            if breaker is not None:
                response = breaker.call(
                    self.client.complete_json, "translator", TRANSLATOR_SCHEMA, messages
                )
            else:
                response = self.client.complete_json(
                    "translator", TRANSLATOR_SCHEMA, messages
                )
            candidate = copy.deepcopy(claim)
            candidate["renderings"].append(
                {
                    "lang": lang,
                    "text": response["text"],
                    "origin": "translated",
                    "human_reviewed": False,
                }
            )
            errors = contracts.validate_claim(candidate)
            if errors:
                raise ContractViolation("claims", errors)
            verdict = verifier.verify(
                candidate,
                attempt=attempt_offset + attempt,
                events=events,
                snapshots=snapshots,
            )
            errors = contracts.validate_verdict(verdict)
            if errors:
                raise ContractViolation("verdicts", errors)
            assert_verdict_ownership(candidate, verdict)
            outcome.attempts = attempt
            outcome.verdicts.append(verdict)
            if verdict["status"] == "verified":
                self.writer.append(self.store, "claims", candidate)
                self.writer.publish(self.bus, "claims", candidate["match_id"], candidate)
                self.writer.append(self.store, "verdicts", verdict)
                self.writer.publish(self.bus, "verdicts", candidate["match_id"], verdict)
                outcome.claim = candidate
                outcome.accepted = candidate["renderings"][-1]
                return outcome
            messages.append(
                {
                    "role": "assistant",
                    "content": json.dumps(
                        {"text": response["text"]}, sort_keys=True, ensure_ascii=False
                    ),
                }
            )
            messages.append(
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "ok": False,
                            "failure_codes": verdict["failure_codes"],
                            "failed_checks": [
                                check
                                for check in verdict["checks"]
                                if check["status"] == "fail"
                            ],
                            "rewrite_hint": verdict.get("rewrite_hint"),
                        },
                        sort_keys=True,
                        ensure_ascii=False,
                    ),
                }
            )
        return outcome
