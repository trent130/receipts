"""Best-effort Foundry mirror with no effect on local metrics."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .harness import HarnessRun


@dataclass(frozen=True, slots=True)
class MirrorResult:
    ok: bool
    result: str | None = None
    error: str | None = None


def dataset_rows(run: HarnessRun) -> list[dict]:
    """The dataset a Foundry evaluation would mirror: no streams, no claims."""
    return [
        {
            "label_id": row["label_id"],
            "expected_status": row["expected"],
            "observed_status": row["observed"],
            "operator": row["operator"],
        }
        for row in run.outcomes
    ]


def grade(sample: dict, item: dict) -> float:
    """Code-based evaluator: 1.0 when the observed status matches the expected one.

    ``sample`` is a mirrored dataset row; ``item`` is the evaluator input. Both are
    accepted as sources so the function works whichever side the preview API fills.
    """
    expected = sample.get("expected_status", item.get("expected_status"))
    observed = item.get("observed_status", sample.get("observed_status"))
    if expected is None or observed is None:
        return 0.0
    return 1.0 if expected == observed else 0.0


def mirror_results(
    rows: list[dict], uploader: Callable[[list[dict]], str] | None = None
) -> MirrorResult:
    if uploader is None:
        return MirrorResult(True, "not_configured")
    try:
        return MirrorResult(True, uploader(rows))
    except Exception as exc:
        return MirrorResult(False, error=str(exc))


def mirror_run(
    run: HarnessRun, uploader: Callable[[list[dict]], str] | None = None
) -> MirrorResult:
    """Mirror a finished run. A failure never changes the run's own numbers."""
    return mirror_results(dataset_rows(run), uploader)
