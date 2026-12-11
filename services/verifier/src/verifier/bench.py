"""Latency measurement for the deterministic and judged verification paths."""

from __future__ import annotations

import time
from collections.abc import Callable
from statistics import median

from receipts_common.llm import LLMClient

from .service import Verifier

DETERMINISTIC_BUDGET_MS = 150.0
JUDGED_BUDGET_MS = 3000.0


def median_check_ms(
    *,
    events: list[dict],
    claims: list[dict],
    claim: dict,
    snapshots: list[dict] | None = None,
    llm_factory: Callable[[], LLMClient] | None = None,
    rounds: int = 15,
) -> float:
    """Median wall time of one full check, with a fresh verifier per round."""
    samples: list[float] = []
    for _ in range(rounds):
        verifier = Verifier(
            events=events,
            claims=claims,
            snapshots=snapshots,
            llm=llm_factory() if llm_factory else None,
        )
        started = time.perf_counter()
        verdict = verifier.check(claim)
        samples.append((time.perf_counter() - started) * 1000)
        if verdict is None:
            raise RuntimeError("benchmark claim did not produce a verdict")
    return median(samples)
