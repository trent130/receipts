"""Overlay compiler command-line interface."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import validate

from receipts_common import jsonio

from .compile import FixedClock, compile_overlays


def _load_json(path: Path):
    return jsonio.load_file(path)


def _write_jsonl(path: Path, documents: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(item, sort_keys=True, allow_nan=False) + "\n" for item in documents),
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="overlay")
    sub = parser.add_subparsers(dest="command", required=True)
    compile_cmd = sub.add_parser("compile")
    for name in ("events", "claims", "verdicts", "snapshots", "profiles"):
        compile_cmd.add_argument(f"--{name}", type=Path, required=True)
    compile_cmd.add_argument(
        "--notices",
        type=Path,
        help="threshold notices (the stats 'notices' topic), optional",
    )
    compile_cmd.add_argument("--compiled-at", required=True)
    compile_cmd.add_argument("--out", type=Path, required=True)
    compile_cmd.add_argument("--streams-dir", type=Path)
    compile_cmd.add_argument("--metrics-out", type=Path)
    compile_cmd.add_argument("--require-reviewed", action="store_true")
    args = parser.parse_args(argv)
    if args.command != "compile":
        return 2
    events = validate.load_jsonl(args.events)
    claims = _load_json(args.claims)
    verdicts = _load_json(args.verdicts)
    snapshots = _load_json(args.snapshots)
    profiles = _load_json(args.profiles)
    notices = _load_json(args.notices) if args.notices else None
    result = compile_overlays(
        events=events,
        claims=claims,
        verdicts=verdicts,
        snapshots=snapshots,
        profiles=profiles,
        clock=FixedClock(args.compiled_at),
        require_reviewed=args.require_reviewed,
        threshold_notices=notices,
    )
    _write_jsonl(args.out, result.overlays)
    if args.streams_dir:
        for profile_id, stream in result.streams_by_profile(profiles).items():
            _write_jsonl(args.streams_dir / f"{profile_id}.jsonl", stream)
    if args.metrics_out:
        args.metrics_out.parent.mkdir(parents=True, exist_ok=True)
        args.metrics_out.write_text(
            json.dumps(result.metrics.as_dict(), indent=2, allow_nan=False) + "\n"
        )
    return 0
