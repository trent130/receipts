#!/usr/bin/env python3
"""Deployed smoke test for the Receipts API.

Streams the demo match's first two minutes at 20x through the API, then reads
the Prometheus metrics and asserts that documents appeared on every pipeline
topic and that zero documents were rejected or dead-lettered.

API contract (owned by the api/web lane, see .agent/QUESTIONS.md):
  GET  /healthz                 200 when ready
  POST /demo/start              {"match_id", "minutes", "speed"}
  GET  /metrics                 Prometheus text exposition

--dry-run prints the plan and is what the offline tests exercise; the HTTP flow
is tested against a local fake server, never against Azure.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from prewarm import probe_health  # noqa: E402

TOPICS = ("events", "snapshots", "claims", "verdicts", "overlays", "matchstate", "recaps")
PUBLISHED = "receipts_documents_published_total"
REJECTED = "receipts_documents_rejected_total"
DEADLETTERED = "receipts_documents_deadlettered_total"

_METRIC = re.compile(
    r"^(?P<name>[a-zA-Z_:][a-zA-Z0-9_:]*)"
    r"(?:\{(?P<labels>.*)\})?"
    r"\s+(?P<value>[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)$"
)
_LABEL = re.compile(r'(\w+)="((?:[^"\\]|\\.)*)"')


def parse_metrics(text: str) -> dict[str, list[tuple[dict[str, str], float]]]:
    """Parse Prometheus text exposition into name -> [(labels, value)]."""
    metrics: dict[str, list[tuple[dict[str, str], float]]] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = _METRIC.match(line)
        if not match:
            continue
        labels = dict(_LABEL.findall(match.group("labels") or ""))
        metrics.setdefault(match.group("name"), []).append((labels, float(match.group("value"))))
    return metrics


def _total(metrics, name: str, **labels: str) -> float:
    total = 0.0
    for entry_labels, value in metrics.get(name, []):
        if all(entry_labels.get(key) == expected for key, expected in labels.items()):
            total += value
    return total


def check_metrics(
    metrics: dict[str, list[tuple[dict[str, str], float]]], topics=TOPICS
) -> list[str]:
    """Return one problem string per failed assertion; empty means pass."""
    problems = []
    for topic in topics:
        if _total(metrics, PUBLISHED, topic=topic) <= 0:
            problems.append(f"no documents published on topic {topic}")
    rejected = _total(metrics, REJECTED)
    if rejected != 0:
        problems.append(f"{rejected:g} documents rejected")
    deadlettered = _total(metrics, DEADLETTERED)
    if deadlettered != 0:
        problems.append(f"{deadlettered:g} documents dead-lettered")
    return problems


def _request(
    url: str, *, method: str = "GET", payload: dict | None = None, timeout: float = 10.0
) -> str:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read().decode("utf-8")
    except OSError as exc:
        raise SystemExit(f"{method} {url} failed: {exc}") from exc


def wait_for_topics(
    base_url: str,
    *,
    timeout: float,
    interval: float,
    topics=TOPICS,
) -> dict[str, list[tuple[dict[str, str], float]]]:
    deadline = time.monotonic() + timeout
    metrics: dict[str, list[tuple[dict[str, str], float]]] = {}
    while time.monotonic() < deadline:
        metrics = parse_metrics(_request(base_url.rstrip("/") + "/metrics"))
        missing = [topic for topic in topics if _total(metrics, PUBLISHED, topic=topic) <= 0]
        if not missing:
            return metrics
        time.sleep(interval)
    missing = [topic for topic in topics if _total(metrics, PUBLISHED, topic=topic) <= 0]
    raise SystemExit(f"timed out waiting for documents on: {', '.join(missing)}")


def plan(args: argparse.Namespace) -> list[str]:
    base = args.base_url.rstrip("/")
    return [
        f"health: GET {base}/healthz",
        f"stream: POST {base}/demo/start match_id={args.match_id} "
        f"minutes={args.minutes} speed={args.speed}x",
        f"wait: poll {base}/metrics up to {args.timeout}s",
        "assert: documents on " + ", ".join(TOPICS),
        f"assert: {REJECTED} == 0 and {DEADLETTERED} == 0",
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", required=True, help="API base URL")
    parser.add_argument("--match-id", default="ngt-ald-demo01")
    parser.add_argument("--minutes", type=int, default=2)
    parser.add_argument("--speed", type=int, default=20)
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument(
        "--dry-run", action="store_true", help="print the plan without network access"
    )
    args = parser.parse_args(argv)

    if args.minutes < 1:
        parser.error("--minutes must be positive")
    if args.speed < 1:
        parser.error("--speed must be positive")
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    if args.interval <= 0:
        parser.error("--interval must be positive")

    if args.dry_run:
        print("\n".join(plan(args)))
        return 0

    probe_health(args.base_url)
    _request(
        args.base_url.rstrip("/") + "/demo/start",
        method="POST",
        payload={"match_id": args.match_id, "minutes": args.minutes, "speed": args.speed},
    )
    metrics = wait_for_topics(args.base_url, timeout=args.timeout, interval=args.interval)
    problems = check_metrics(metrics)
    if problems:
        raise SystemExit("smoke test failed: " + "; ".join(problems))
    print(
        f"smoke ok: {args.minutes} minutes at {args.speed}x on {args.match_id}, "
        "documents on every topic, zero rejected"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
