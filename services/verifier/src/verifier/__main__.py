"""CLI: ``python -m verifier check|eval|bench``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import validate as contracts

from receipts_common import jsonio

from .bench import DETERMINISTIC_BUDGET_MS, median_check_ms
from .eval import evaluate_manifest
from .service import RewriteLimitReached, Verifier


def _read_jsonl(path: str) -> list[dict]:
    return [
        jsonio.loads(line)
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _read_json(path: str) -> list[dict]:
    return jsonio.load_file(path)


def _fail(document: str, errors: list[str]) -> None:
    raise SystemExit(f"{document} violates the contract: " + "; ".join(errors))


def _load_inputs(args) -> tuple[list[dict], list[dict], list[dict] | None]:
    events = _read_jsonl(args.events)
    if not events:
        raise SystemExit(f"event stream {args.events} is empty")
    for event in events:
        errors = contracts.validate_event(event)
        if errors:
            _fail(f"event {event.get('event_id')}", errors)
    claims = _read_json(args.claims)
    for claim in claims:
        errors = contracts.validate_claim(claim)
        if errors:
            _fail(f"claim {claim.get('claim_id')}", errors)
    snapshots = _read_json(args.snapshots) if args.snapshots else None
    for snapshot in snapshots or []:
        errors = contracts.validate_snapshot(snapshot)
        if errors:
            _fail(f"snapshot {snapshot.get('snapshot_id')}", errors)
    return events, claims, snapshots


def _check(args) -> int:
    events, claims, snapshots = _load_inputs(args)
    verifier = Verifier(events=events, claims=claims, snapshots=snapshots)
    verdicts: list[dict] = []
    failed: list[str] = []
    for claim in claims:
        try:
            verdict = verifier.check(claim)
        except RewriteLimitReached as exc:
            print(f"FAIL {claim['claim_id']}: {exc}", file=sys.stderr)
            failed.append(claim["claim_id"])
            continue
        if verdict is not None:
            verdicts.append(verdict)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(verdicts, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"{len(verdicts)}/{len(claims)} verdicts written to {out}")
    return 0 if not failed and len(verdicts) == len(claims) else 1


def _eval(args) -> int:
    report = evaluate_manifest(
        args.manifest,
        snapshots=_read_json(args.snapshots) if args.snapshots else None,
    )
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    gates = report["gates"]
    counts = report["counts"]
    judge = report["judge_class"]
    print(
        "deterministic_catch_rate={:.4f} clean_false_reject_rate={:.4f} "
        "pending={} mismatched={} judge_class={}/{}".format(
            gates["deterministic_catch_rate"],
            gates["clean_false_reject_rate"],
            counts["pending"],
            counts["mismatched"],
            judge["caught"],
            judge["total"],
        )
    )
    ok = (
        gates["deterministic_catch_rate"] == 1.0
        and gates["clean_false_reject_rate"] == 0.0
        and counts["pending"] == 0
    )
    return 0 if ok else 1


def _bench(args) -> int:
    events, claims, snapshots = _load_inputs(args)
    claim = next((item for item in claims if item["claim_id"] == args.claim_id), None)
    if claim is None:
        raise SystemExit(f"claim {args.claim_id} not found")
    elapsed = median_check_ms(
        events=events, claims=claims, claim=claim, snapshots=snapshots, rounds=args.rounds
    )
    print(f"deterministic median={elapsed:.3f}ms budget={DETERMINISTIC_BUDGET_MS}ms")
    return 0 if elapsed < DETERMINISTIC_BUDGET_MS else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="verifier")
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="verify claims and write verdicts")
    check.add_argument("--events", required=True)
    check.add_argument("--claims", required=True)
    check.add_argument("--snapshots")
    check.add_argument("--out", required=True)
    check.set_defaults(func=_check)

    evaluate = sub.add_parser("eval", help="run the verifier over an eval manifest")
    evaluate.add_argument("--manifest", required=True)
    evaluate.add_argument("--snapshots")
    evaluate.add_argument("--out")
    evaluate.set_defaults(func=_eval)

    bench = sub.add_parser("bench", help="measure the deterministic check latency")
    bench.add_argument("--events", required=True)
    bench.add_argument("--claims", required=True)
    bench.add_argument("--snapshots")
    bench.add_argument("--claim-id", required=True)
    bench.add_argument("--rounds", type=int, default=15)
    bench.set_defaults(func=_bench)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
