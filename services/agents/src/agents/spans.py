"""Stage spans for agent stages that the foundation telemetry does not name.

``receipts_common.telemetry.stage_span`` only accepts the four pipeline stage
names (interpret, explain, verify, render) and lives in the read-only foundation.
Translation and recap spans are emitted here with the same tracer so that every
stage of a claim's timing is reconstructable (requirement 6.3). A cross-lane
request asks the foundation to make the stage vocabulary extensible.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager

from receipts_common import telemetry


@contextmanager
def agent_span(
    name: str,
    *,
    match_id: str | None = None,
    claim_id: str | None = None,
) -> Iterator[object]:
    if name not in {"translate", "recap_claim", "recap"}:
        raise ValueError(f"unknown agent stage {name!r}")
    started = time.perf_counter()
    # The foundation owns tracer configuration; reuse it rather than a second provider.
    with telemetry._get_tracer().start_as_current_span(name) as span:
        if match_id is not None:
            span.set_attribute("match_id", match_id)
        if claim_id is not None:
            span.set_attribute("claim_id", claim_id)
        try:
            yield span
        finally:
            span.set_attribute("duration_ms", (time.perf_counter() - started) * 1000)
