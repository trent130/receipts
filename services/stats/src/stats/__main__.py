"""Stats CLI: emit a validated whole-match snapshot and match state for a stream.

The CLI is the acceptance path for a demo match. It uses the same in-memory
document store as the local runner, so match state is built and checked exactly
as it is in the pipeline (key moments come from the store's eligible claims; a
stream with no claims yields an empty list). Every document it writes has
already passed its contract validator inside the service.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from receipts_common.store import MemoryStore

from .service import StatsDocumentError, StatsRequestError, StatsService
from .standing import STANDING_TEAM_METRICS
from .state import whole_match_requests
from .stream import load_events


def _write_json(path: Path, document: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="stats")
    parser.add_argument("--events", required=True, type=Path)
    parser.add_argument("--snapshots-out", required=True, type=Path)
    parser.add_argument("--state-out", required=True, type=Path)
    args = parser.parse_args(argv)
    events = load_events(args.events)
    service = StatsService(events, store=MemoryStore())
    as_of = len(events)
    try:
        now = service.match_time_ms(as_of)
        window = {"from_ms": 0, "to_ms": now}
        standing = service.snapshot(
            service.match_id,
            as_of,
            window,
            [
                {
                    "subject": {"entity_type": "team", "entity_id": team_id},
                    "metrics": list(STANDING_TEAM_METRICS),
                }
                for team_id in service.teams
            ],
        )
        # Build the snapshot the state will cite first, so the state reuses this
        # exact document (and id) from the service cache instead of a second one.
        whole_match = service.snapshot(
            service.match_id,
            as_of,
            window,
            whole_match_requests(service, service.match_id),
        )
        state = service.match_state(service.match_id, as_of)
    except (StatsRequestError, StatsDocumentError) as exc:
        # A stream ending at 0 ms has no positive whole-match window; report it
        # as a one-line error instead of a traceback.
        print(f"stats: {exc}", file=sys.stderr)
        return 1
    if state["snapshot_id"] != whole_match["snapshot_id"]:
        raise RuntimeError(
            "match state cites "
            f"{state['snapshot_id']} but the CLI built {whole_match['snapshot_id']}"
        )
    _write_json(args.snapshots_out, [standing, whole_match])
    _write_json(args.state_out, state)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
