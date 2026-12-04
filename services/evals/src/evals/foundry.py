"""Best-effort Foundry mirror with no effect on local metrics."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class MirrorResult:
    ok: bool
    result: str | None = None
    error: str | None = None


def mirror_results(
    rows: list[dict], uploader: Callable[[list[dict]], str] | None = None
) -> MirrorResult:
    if uploader is None:
        return MirrorResult(True, "not_configured")
    try:
        return MirrorResult(True, uploader(rows))
    except Exception as exc:
        return MirrorResult(False, error=str(exc))
