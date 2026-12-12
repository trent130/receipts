"""Demo mode: inject a deliberately bad claim and show the verification loop.

Everything here is deterministic: the operator, the corruption and the ids are
derived from the fixture state, never from randomness or the wall clock. The
injected claims are audit objects only; no overlay is ever compiled from them.
"""

from __future__ import annotations

import copy
import math

import validate as contracts

from .fixtures import FixtureWorld
from .replay import ALLOWED_SPEEDS

# Mirrors contracts/schemas/common.schema.json x-corruption-operators (a subset).
OPERATOR_FAILURE: dict[str, str] = {
    "perturb_value": "wrong_value",
    "flip_comparison": "wrong_comparison",
    "flip_trend": "wrong_trend_direction",
    "shift_window": "wrong_time_window",
    "swap_player": "wrong_player",
    "embellish_rendering": "rendering_adds_detail",
}

DEFAULT_OPERATOR_BY_KIND: dict[str, str] = {
    "metric_value": "perturb_value",
    "metric_comparison": "flip_comparison",
    "metric_trend": "flip_trend",
    "event_occurred": "shift_window",
    "causal_explanation": "embellish_rendering",
}

REWRITE_HINT: dict[str, str] = {
    "wrong_value": "Use the recomputed value from the stats snapshot, not the narrated estimate.",
    "wrong_comparison": "Compare the two subjects in the correct direction.",
    "wrong_trend_direction": "Check both windows; the trend direction is inverted.",
    "wrong_time_window": "Cite the window the event actually falls in.",
    "wrong_player": "Attribute the event to the player who performed it.",
    "rendering_adds_detail": "Soften the rendering to what the mechanism supports.",
}


def _next_id(existing: list[str], prefix: str) -> str:
    numbers = [
        int(value[len(prefix) :])
        for value in existing
        if value.startswith(prefix) and value[len(prefix) :].isdigit()
    ]
    return f"{prefix}{max(numbers, default=0) + 1:07d}"


def _corrupt_assertion(world: FixtureWorld, claim: dict, operator: str) -> dict:
    assertion = copy.deepcopy(claim["assertion"])
    kind = assertion["kind"]
    if operator == "perturb_value" and kind == "metric_value":
        assertion["value"] = round(assertion["value"] + 0.05, 4)
    elif operator == "flip_comparison" and kind == "metric_comparison":
        assertion["relation"] = {"greater": "less", "less": "greater", "roughly_equal": "greater"}[
            assertion["relation"]
        ]
    elif operator == "flip_trend" and kind == "metric_trend":
        assertion["direction"] = {
            "increase": "decrease",
            "decrease": "increase",
            "stable": "increase",
        }[assertion["direction"]]
    elif operator == "shift_window" and kind == "event_occurred":
        assertion["window"] = {
            "from_ms": assertion["window"]["from_ms"] + 1000,
            "to_ms": assertion["window"]["to_ms"] + 1000,
        }
    elif operator == "swap_player" and kind == "event_occurred":
        subject = assertion.get("subject")
        if subject is None or subject["entity_type"] != "player":
            raise ValueError("swap_player needs a claim about a player")
        other = next(p["player_id"] for p in world.roster if p["player_id"] != subject["entity_id"])
        assertion["subject"] = {**subject, "entity_id": other}
    elif operator == "embellish_rendering":
        pass  # the corruption lives in the rendering below
    else:
        raise ValueError(f"operator {operator!r} cannot corrupt a {kind} assertion")
    return assertion


def _corrupt_renderings(claim: dict, operator: str) -> list[dict]:
    renderings = copy.deepcopy(claim["renderings"])
    if operator == "embellish_rendering":
        for rendering in renderings:
            if rendering["lang"] == "en":
                suffix = " A moment of pure genius."
                if len(rendering["text"]) + len(suffix) <= 400:
                    rendering["text"] += suffix
                break
    return renderings


def _rejection_checks(
    original_verdict: dict, failure_code: str, claim: dict, corrupted: dict
) -> list[dict]:
    allowed = contracts.FAILURE_CODE_CHECKS[failure_code]
    checks = copy.deepcopy(original_verdict["checks"])
    target = next((c for c in checks if c["check"] in allowed), None)
    if target is None:
        target = {"check": allowed[0], "status": "pass"}
        checks.append(target)
    target["status"] = "fail"
    target.pop("detail", None)
    if target["check"] == "assertion_numeric_match":
        assertion = claim["assertion"]
        target["expected"] = assertion.get("value")
        target["observed"] = corrupted["assertion"].get("value")
    if target["check"] == "rendering_entails_assertion":
        target["lang"] = "en"
        target["detail"] = "The rendering claims more than the assertion supports."
    return checks


class DemoSessionConflict(RuntimeError):
    """A different demo run was requested while one already exists."""


class DemoController:
    def __init__(self, world: FixtureWorld, replay=None) -> None:
        self.world = world
        self.replay = replay
        self.injections: list[dict] = []
        self._session: dict | None = None

    # ---------------------------------------------------------------- lifecycle
    @property
    def match_minutes(self) -> int:
        return max(1, math.ceil(self.world.duration_ms / 60_000))

    def start(
        self,
        *,
        match_id: str | None = None,
        minutes: int | None = None,
        speed: float | None = None,
    ) -> dict:
        """Start the fixture replay once; repeated identical requests are no-ops.

        The request is validated at the boundary. A second request with other
        parameters while a session exists is a conflict, never a silent restart.
        """
        if match_id is not None and match_id != self.world.match_id:
            raise KeyError(match_id)
        if minutes is None:
            minutes = min(2, self.match_minutes)
        if (
            isinstance(minutes, bool)
            or not isinstance(minutes, int)
            or not 1 <= minutes <= self.match_minutes
        ):
            raise ValueError(
                f"minutes must be an integer between 1 and {self.match_minutes}"
            )
        if speed is None:
            speed = 20.0
        if (
            isinstance(speed, bool)
            or not isinstance(speed, (int, float))
            or float(speed) not in ALLOWED_SPEEDS
        ):
            raise ValueError(f"speed must be one of {list(ALLOWED_SPEEDS)}")
        speed = float(speed)
        requested = {
            "match_id": self.world.match_id,
            "minutes": minutes,
            "speed": speed,
        }
        if self._session is not None:
            if any(self._session[key] != value for key, value in requested.items()):
                raise DemoSessionConflict(
                    "a demo session already exists with different parameters"
                )
            return self.session()
        if self.replay is not None:
            self.replay.seek(0)
            self.replay.set_speed(speed)
            self.replay.play()
        self._session = {
            **requested,
            "session_id": f"demo_{self.world.match_id}_{minutes}m_{speed:g}x",
            "stopped": False,
        }
        return self.session()

    def stop(self) -> dict:
        if self._session is None:
            raise LookupError("no demo session has been started")
        if self.replay is not None:
            self.replay.pause()
        self._session["stopped"] = True
        return self.session()

    def session(self) -> dict | None:
        if self._session is None:
            return None
        document = copy.deepcopy(self._session)
        if self.replay is not None:
            replay = self.replay.state()
            document.update(
                {
                    "position_ms": replay["position_ms"],
                    "duration_ms": replay["duration_ms"],
                    "playing": replay["playing"],
                    "speed": replay["speed"],
                }
            )
        if document.pop("stopped"):
            document["status"] = "stopped"
        elif document.get("playing"):
            document["status"] = "running"
        else:
            document["status"] = "paused"
        return document

    # ---------------------------------------------------------------- candidates
    def candidates(self, limit: int = 8) -> list[dict]:
        superseded = self.world.superseded_ids()
        usable = [
            c
            for c in self.world.claims
            if self.world.is_verified(c["claim_id"]) and c["claim_id"] not in superseded
        ]
        usable.sort(key=lambda c: (-c["as_of_seq"], c["claim_id"]))
        return usable[:limit]

    def operators(self) -> list[dict]:
        result = []
        for operator, failure in OPERATOR_FAILURE.items():
            kinds = sorted(k for k, op in DEFAULT_OPERATOR_BY_KIND.items() if op == operator)
            if operator == "swap_player":
                kinds = ["event_occurred"]
            result.append({"operator": operator, "failure_code": failure, "assertion_kinds": kinds})
        return result

    # ------------------------------------------------------------------- inject
    def inject(self, claim_id: str | None = None, operator: str | None = None) -> dict:
        candidates = self.candidates(limit=1000)
        if not candidates:
            raise LookupError("no verified claim is available to corrupt")
        if claim_id is not None:
            claim = next((c for c in candidates if c["claim_id"] == claim_id), None)
            if claim is None:
                raise KeyError(claim_id)
        else:
            claim = candidates[0]
        chosen = operator or DEFAULT_OPERATOR_BY_KIND[claim["assertion"]["kind"]]
        if chosen not in OPERATOR_FAILURE:
            raise ValueError(f"unknown operator {chosen!r}")
        failure_code = OPERATOR_FAILURE[chosen]

        original_verdict = self.world.latest_verdict(claim["claim_id"])
        if original_verdict is None or original_verdict["status"] != "verified":
            raise LookupError(f"{claim['claim_id']} has no verified verdict")

        all_claims = (
            [c["claim_id"] for c in self.world.claims]
            + [inj["corrupted_claim"]["claim_id"] for inj in self.injections]
            + [inj["rewritten_claim"]["claim_id"] for inj in self.injections]
        )
        all_verdicts = (
            [v["verdict_id"] for v in self.world.verdicts]
            + [inj["rejection"]["verdict_id"] for inj in self.injections]
            + [inj["verification"]["verdict_id"] for inj in self.injections]
        )

        corrupted = copy.deepcopy(claim)
        corrupted["claim_id"] = _next_id(all_claims, "cl_")
        corrupted["assertion"] = _corrupt_assertion(self.world, claim, chosen)
        corrupted["renderings"] = _corrupt_renderings(claim, chosen)
        corrupted.pop("supersedes", None)
        errors = contracts.validate_claim(corrupted)
        if errors:
            raise ValueError(f"corrupted claim is invalid: {errors[0]}")

        rejection = {
            "schema_version": "1.0.0",
            "verdict_id": _next_id(all_verdicts, "vd_"),
            "claim_id": corrupted["claim_id"],
            "match_id": claim["match_id"],
            "attempt": min(10, original_verdict["attempt"] + 1),
            "verifier": copy.deepcopy(original_verdict["verifier"]),
            "status": "rejected",
            "checks": _rejection_checks(original_verdict, failure_code, claim, corrupted),
            "failure_codes": [failure_code],
            "rewrite_hint": REWRITE_HINT[failure_code],
            "latency_ms": 250,
        }
        errors = contracts.validate_verdict(rejection)
        if errors:
            raise ValueError(f"rejection verdict is invalid: {errors[0]}")

        rewritten = copy.deepcopy(claim)
        rewritten["claim_id"] = _next_id(all_claims + [corrupted["claim_id"]], "cl_")
        rewritten["supersedes"] = corrupted["claim_id"]
        errors = contracts.validate_claim(rewritten)
        if errors:
            raise ValueError(f"rewritten claim is invalid: {errors[0]}")

        checks = copy.deepcopy(original_verdict["checks"])
        for check in checks:
            check["status"] = "pass"
            if check["check"] == "assertion_numeric_match":
                value = claim["assertion"].get("value")
                check["expected"] = value
                check["observed"] = value
        verification = {
            "schema_version": "1.0.0",
            "verdict_id": _next_id(all_verdicts + [rejection["verdict_id"]], "vd_"),
            "claim_id": rewritten["claim_id"],
            "match_id": claim["match_id"],
            "attempt": min(10, rejection["attempt"] + 1),
            "verifier": copy.deepcopy(original_verdict["verifier"]),
            "status": "verified",
            "checks": checks,
            "failure_codes": [],
            "latency_ms": 300,
        }
        errors = contracts.validate_verdict(verification)
        if errors:
            raise ValueError(f"verification verdict is invalid: {errors[0]}")

        injection = {
            "operator": chosen,
            "failure_code": failure_code,
            "original_claim": claim,
            "corrupted_claim": corrupted,
            "rejection": rejection,
            "rewrite_hint": rejection["rewrite_hint"],
            "rewritten_claim": rewritten,
            "verification": verification,
            "shown": False,
        }
        self.injections.append(injection)
        return injection
