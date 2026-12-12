"""Eval lane command-line interface."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from receipts_common import jsonio

from .audit import check_attribution
from .builder import build_eval_set
from .fixture_set import bootstrap_fixture_sources, clone_stream
from .freeze import freeze_set
from .harness import import_rewriter, import_verifier, run_harness
from .report import write_report


def _load_jsonl(path: Path) -> list[dict]:
    return [
        jsonio.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line
    ]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="evals")
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build-fixture", help="build a deterministic local fixture set")
    build.add_argument("--out", type=Path, required=True)
    build.add_argument("--hands", type=Path)
    build.add_argument("--set-version", default="0.1.0")
    build.add_argument("--max-per-operator", type=int, default=30)
    build.add_argument("--no-minimums", action="store_true")
    run = sub.add_parser("run", help="run a Verifier module and write a report")
    run.add_argument("--manifest", type=Path, required=True)
    run.add_argument("--verifier", required=True)
    run.add_argument("--verifier-version")
    run.add_argument("--rewriter", help="Narrator rewrite callable, for the rewrite metric")
    run.add_argument("--split", choices=("dev", "test", "both"), default="dev")
    run.add_argument("--report", type=Path, default=Path("docs/eval-report.md"))
    freeze = sub.add_parser("freeze", help="record the test split as read-only")
    freeze.add_argument("--manifest", type=Path, required=True)
    freeze.add_argument("--record", type=Path)
    audit = sub.add_parser("audit", help="check expected codes against the deterministic layer")
    audit.add_argument("--manifest", type=Path, required=True)
    return parser


def _instantiate(value):
    return value() if isinstance(value, type) else value


def main() -> int:
    args = _parser().parse_args()
    try:
        if args.command == "build-fixture":
            root = Path(__file__).resolve().parents[4]
            source_path = root / "contracts" / "examples" / "valid" / "match_stream.jsonl"
            source = _load_jsonl(source_path)
            streams = {
                "ngt-ald-dev01": clone_stream(source, "ngt-ald-dev01"),
                "ngt-ald-test01": clone_stream(source, "ngt-ald-test01"),
            }
            sources = bootstrap_fixture_sources(
                streams, clean_per_match={"ngt-ald-dev01": 160, "ngt-ald-test01": 160}
            )
            from .builder import BuilderConfig

            build_eval_set(
                args.out,
                streams=streams,
                clean_claims=sources,
                config=BuilderConfig(
                    seed=7,
                    set_version=args.set_version,
                    hand_dir=args.hands,
                    enforce_minimums=not args.no_minimums,
                    max_per_operator=args.max_per_operator,
                ),
            )
            print(f"built {args.out}")
            return 0
        if args.command == "freeze":
            path = freeze_set(args.manifest, args.record)
            print(f"froze {args.manifest} -> {path}")
            return 0
        if args.command == "audit":
            errors = check_attribution(args.manifest)
            for error in errors:
                print(f"FAIL {error}", file=sys.stderr)
            if errors:
                return 1
            print(f"OK: attribution matches the deterministic layer for {args.manifest}")
            return 0
        if args.command == "run":
            verifier = _instantiate(import_verifier(args.verifier))
            rewriter = _instantiate(import_rewriter(args.rewriter)) if args.rewriter else None
            verifier_version = args.verifier_version or getattr(verifier, "version", None)
            splits = ("dev", "test") if args.split == "both" else (args.split,)
            runs = [
                run_harness(
                    args.manifest,
                    verifier,
                    split=split,
                    verifier_version=verifier_version,
                    rewriter=rewriter,
                )
                for split in splits
            ]
            write_report(runs if len(runs) > 1 else runs[0], args.report)
            print(f"wrote {args.report}")
            return 0
    except Exception as exc:
        print(f"evals: {exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
