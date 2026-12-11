#!/usr/bin/env python3
"""Pre-warm container apps before a recording session.

Workers scale to zero when idle, so the first events of a recording would pay
the cold-start cost. This script:

1. probes the API /healthz until it answers (the API is always warm),
2. publishes one validated synthetic warm-up event from the contract examples
   to the events hub, which wakes the stats -> agents chain,
3. re-probes health and prints the result.

--dry-run prints the plan without network access and is what the offline tests
exercise. Without EVENTHUB_NAMESPACE (or --namespace) the real run fails closed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_EVENT_FILE = ROOT / "contracts" / "examples" / "valid" / "match_stream.jsonl"


def load_warmup_event(path: Path) -> dict:
    from receipts_common.io import validate_document

    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            document = json.loads(line)
            validate_document("events", document)
            return document
    raise SystemExit(f"no event in {path}")


def probe_health(
    base_url: str, *, attempts: int = 30, delay: float = 2.0, timeout: float = 5.0
) -> None:
    url = base_url.rstrip("/") + "/healthz"
    last_error: Exception | None = None
    for _ in range(attempts):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response:
                if response.status == 200:
                    return
                last_error = RuntimeError(f"{url} returned {response.status}")
        except OSError as exc:
            last_error = exc
        time.sleep(delay)
    raise SystemExit(f"API did not become healthy at {url}: {last_error}")


def plan(args: argparse.Namespace) -> list[str]:
    return [
        f"api: probe {args.base_url.rstrip('/')}/healthz "
        f"({args.attempts} attempts, {args.delay}s apart)",
        f"warmup: publish the first validated event of {args.event_file} to topic events",
        f"bus: namespace "
        f"{args.namespace or os.environ.get('EVENTHUB_NAMESPACE', '<EVENTHUB_NAMESPACE>')}",
        "verify: probe /healthz again and report",
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", required=True, help="API base URL")
    parser.add_argument("--event-file", type=Path, default=DEFAULT_EVENT_FILE)
    parser.add_argument(
        "--namespace", default=None, help="Event Hubs namespace (or EVENTHUB_NAMESPACE)"
    )
    parser.add_argument("--attempts", type=int, default=30)
    parser.add_argument("--delay", type=float, default=2.0)
    parser.add_argument(
        "--dry-run", action="store_true", help="print the plan without network access"
    )
    args = parser.parse_args(argv)

    if args.attempts < 1:
        parser.error("--attempts must be positive")
    if args.delay < 0:
        parser.error("--delay cannot be negative")

    if args.dry_run:
        print("\n".join(plan(args)))
        return 0

    namespace = args.namespace or os.environ.get("EVENTHUB_NAMESPACE", "")
    if not namespace:
        raise SystemExit("EVENTHUB_NAMESPACE or --namespace is required for a real warm-up")

    event = load_warmup_event(args.event_file)
    probe_health(args.base_url, attempts=args.attempts, delay=args.delay)

    from receipts_common.bus.eventhubs import EventHubsBus

    bus = EventHubsBus(namespace)
    try:
        bus.publish("events", event["match_id"], event)
    finally:
        bus.close()

    probe_health(args.base_url, attempts=args.attempts, delay=args.delay)
    print(f"warmed with event {event['event_id']} for match {event['match_id']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
