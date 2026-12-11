"""Review test for task 1, requirement 4.1 / protocol checklist item 8.

One StatsService instance is the natural home for both the runner's snapshot calls and
the Verifier's recompute calls. The context cache is shared mutable state: ``_context``
does a ``get`` and then a separate ``move_to_end``, so another thread's eviction can
remove the key between the two operations and raise KeyError.
"""

from __future__ import annotations

import sys
import threading

from stats.service import StatsService

MATCH_ID = "ngt-ald-demo01"
TEAM = {"entity_type": "team", "entity_id": "t_ngt"}


def test_concurrent_recompute_on_one_service_does_not_raise(fixture_events):
    old_interval = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    try:
        service = StatsService(fixture_events, context_cache_size=1)
        errors: list[tuple[int, str, str]] = []
        barrier = threading.Barrier(4)

        def worker(worker_id: int) -> None:
            barrier.wait()
            try:
                for i in range(1500):
                    as_of_seq = (worker_id * 3 + i) % len(fixture_events) + 1
                    as_of_time = fixture_events[as_of_seq - 1]["match_time_ms"]
                    if as_of_time == 0:
                        continue
                    service.recompute(
                        TEAM,
                        "passes",
                        {"from_ms": 0, "to_ms": as_of_time},
                        as_of_seq,
                    )
            except BaseException as exc:  # noqa: BLE001 - report every failure to the test
                errors.append((worker_id, type(exc).__name__, str(exc)))

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    finally:
        sys.setswitchinterval(old_interval)

    assert errors == []
