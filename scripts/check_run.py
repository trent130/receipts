"""Validate one exported demo run against the contracts and end-to-end invariants.

The run directory is written by ``scripts/demo.py``: one JSONL file per bus topic
plus ``profiles.json``, ``dead_letters.jsonl`` and ``overlay_metrics.json``.

Checks (spec 09 requirements 2.1, 2.2, 2.3, 2.4, 2.5):

1. every document passes its schema validator;
2. ``validate.validate_all`` passes with every semantic check (stream, claims,
   verdicts, overlays, snapshots, profiles, state, recap) and
   ``require_reviewed=True`` so no unreviewed non-English text is shown;
3. no shown overlay cites an unverified or superseded claim;
4. no dead-lettered documents;
5. two runs are identical apart from wall-clock fields (``--compare``).

Exit code 0 only when every check passes. Results are written to
``<run-dir>/check_run.json`` for ``scripts/report.py``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _name in ("common", "generator", "stats", "verifier", "agents", "overlay", "evals", "api"):
    _path = ROOT / "services" / _name / "src"
    if _path.is_dir() and str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import validate as contracts  # noqa: E402

from receipts_common import jsonio  # noqa: E402

#: topic file -> contract kind (None: not a contract document)
TOPICS = {
    "events": "events",
    "snapshots": "snapshots",
    "claims": "claims",
    "verdicts": "verdicts",
    "overlays": "overlays",
    "matchstate": "matchstate",
    "recaps": "recaps",
}
#: non-contract documents with their own shape checks
NOTICES = "notices"
DEAD_LETTERS = "dead_letters.jsonl"
PROFILES = "profiles.json"
METRICS = "overlay_metrics.json"
RUN = "run.json"
CHECK = "check_run.json"

SHOWN = ("scheduled", "preempted")

#: Wall-clock fields excluded from the determinism guarantee.
WALL_CLOCK_FIELDS = {
    "events": ("emitted_at",),
    "overlays": ("latency",),
    "verdicts": ("latency_ms",),
}


def _read_jsonl(path: Path) -> list[dict]:
    return [
        jsonio.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def load_run(run_dir: Path) -> dict[str, Any]:
    """Read an exported run; missing topics are empty, a missing events file is an error."""
    documents: dict[str, Any] = {}
    for topic in (*TOPICS, NOTICES):
        path = run_dir / f"{topic}.jsonl"
        documents[topic] = _read_jsonl(path) if path.is_file() else []
    if not documents["events"]:
        raise SystemExit(f"check_run: {run_dir} has no events.jsonl; run make demo first")
    profiles_path = run_dir / PROFILES
    documents["profiles"] = jsonio.load_file(profiles_path) if profiles_path.is_file() else []
    dead_path = run_dir / DEAD_LETTERS
    documents["dead_letters"] = _read_jsonl(dead_path) if dead_path.is_file() else []
    metrics_path = run_dir / METRICS
    documents["overlay_metrics"] = (
        jsonio.load_file(metrics_path) if metrics_path.is_file() else {}
    )
    run_path = run_dir / RUN
    documents["run"] = jsonio.load_file(run_path) if run_path.is_file() else {}
    return documents


def _latest_verdicts(verdicts: list[dict]) -> dict[str, dict]:
    latest: dict[str, dict] = {}
    for verdict in verdicts:
        current = latest.get(verdict["claim_id"])
        if current is None or (verdict["attempt"], verdict["verdict_id"]) > (
            current["attempt"],
            current["verdict_id"],
        ):
            latest[verdict["claim_id"]] = verdict
    return latest


def unverified_shown(
    overlays: list[dict], claims: list[dict], verdicts: list[dict]
) -> list[dict]:
    """Shown overlays citing a claim without a verified latest verdict or superseded."""
    latest = _latest_verdicts(verdicts)
    superseded = {claim["supersedes"] for claim in claims if "supersedes" in claim}
    offenders: list[dict] = []
    for overlay in overlays:
        if overlay.get("disposition") not in SHOWN:
            continue
        for claim_id in overlay.get("source", {}).get("claim_ids", []):
            verdict = latest.get(claim_id)
            reason = None
            if verdict is None:
                reason = "no verdict"
            elif verdict["status"] != "verified":
                reason = f"latest verdict is {verdict['status']}"
            elif claim_id in superseded:
                reason = "claim is superseded"
            if reason:
                offenders.append(
                    {
                        "overlay_id": overlay["overlay_id"],
                        "claim_id": claim_id,
                        "reason": reason,
                    }
                )
    return offenders


def unreviewed_shown(overlays: list[dict], claims: list[dict]) -> list[dict]:
    """Shown non-English overlays whose source rendering is not human reviewed."""
    by_id = {claim["claim_id"]: claim for claim in claims}
    offenders: list[dict] = []
    for overlay in overlays:
        if overlay.get("disposition") not in SHOWN or overlay.get("lang") == "en":
            continue
        for claim_id in overlay.get("source", {}).get("claim_ids", []):
            claim = by_id.get(claim_id)
            rendering = next(
                (r for r in (claim or {}).get("renderings", []) if r["lang"] == overlay["lang"]),
                None,
            )
            if rendering is None or not rendering["human_reviewed"]:
                offenders.append(
                    {
                        "overlay_id": overlay["overlay_id"],
                        "claim_id": claim_id,
                        "lang": overlay["lang"],
                        "reason": "no rendering" if rendering is None else "not reviewed",
                    }
                )
    return offenders


def _notice_errors(notice: dict) -> list[str]:
    """The current internal notice convention (no contract schema exists yet)."""
    required = {
        "type",
        "match_id",
        "seq",
        "match_time_ms",
        "player_id",
        "metric",
        "snapshot_metric",
        "threshold",
        "observed",
        "snapshot_id",
    }
    errors = []
    if set(notice) != required:
        errors.append(f"fields: expected {sorted(required)}")
    if notice.get("type") != "threshold":
        errors.append("type: must be 'threshold'")
    for field in ("threshold", "observed"):
        value = notice.get(field)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            errors.append(f"{field}: must be a number")
    return errors


def duplicate_team_errors(events: list[dict]) -> list[str]:
    """FC-1 mitigation: a metadata event's teams must be distinct and two-sided.

    The frozen semantic checker accepts a repeated team id (the schema has no
    ``uniqueItems``), and a ``team_id -> team`` map would silently drop one entry.
    The metadata event must name two distinct teams, exactly one home and one away.
    """
    errors: list[str] = []
    for event in events:
        if event.get("type") != "match_metadata":
            continue
        teams = (event.get("payload") or {}).get("teams") or []
        team_ids = [team.get("team_id") for team in teams]
        duplicates = sorted({team_id for team_id in team_ids if team_ids.count(team_id) > 1})
        home = sum(1 for team in teams if team.get("side") == "home")
        away = sum(1 for team in teams if team.get("side") == "away")
        problems = []
        if duplicates:
            problems.append(f"duplicate team_id(s) {duplicates}")
        if home != 1 or away != 1:
            problems.append(f"expected one home and one away side, got {home} home/{away} away")
        if problems:
            errors.append(
                f"metadata event match {event.get('match_id')} seq {event.get('seq')}: "
                + "; ".join(problems)
            )
    return errors


def check_run(
    run_dir: Path,
    *,
    require_reviewed: bool = True,
    write: bool = True,
) -> dict[str, Any]:
    """Run every invariant and return the machine-readable result."""
    documents = load_run(run_dir)
    invalid: list[dict] = []
    for topic, kind in TOPICS.items():
        validator = {
            "events": contracts.validate_event,
            "snapshots": contracts.validate_snapshot,
            "claims": contracts.validate_claim,
            "verdicts": contracts.validate_verdict,
            "overlays": contracts.validate_overlay,
            "matchstate": contracts.validate_match_state,
            "recaps": contracts.validate_recap,
        }[kind]
        for index, document in enumerate(documents[topic]):
            errors = validator(document)
            if errors:
                invalid.append(
                    {"topic": topic, "index": index, "errors": errors[:5]}
                )
    for index, profile in enumerate(documents["profiles"]):
        errors = contracts.validate_profile(profile)
        if errors:
            invalid.append({"topic": "profiles", "index": index, "errors": errors[:5]})
    for index, notice in enumerate(documents[NOTICES]):
        errors = _notice_errors(notice)
        if errors:
            invalid.append({"topic": NOTICES, "index": index, "errors": errors})

    states = documents["matchstate"]
    state = max(states, key=lambda item: item["as_of_seq"]) if states else None
    recaps = documents["recaps"]
    recap = recaps[-1] if recaps else None
    semantic_errors = duplicate_team_errors(documents["events"]) + contracts.validate_all(
        documents["events"],
        claims=documents["claims"],
        verdicts=documents["verdicts"],
        overlays=documents["overlays"],
        require_reviewed=require_reviewed,
        snapshots=documents["snapshots"],
        profiles=documents["profiles"],
        state=state,
        recap=recap,
    )

    shown_offenders = unverified_shown(
        documents["overlays"], documents["claims"], documents["verdicts"]
    )
    reviewed_offenders = unreviewed_shown(documents["overlays"], documents["claims"])

    counts = {topic: len(items) for topic, items in documents.items() if isinstance(items, list)}
    counts["profiles"] = len(documents["profiles"])
    counts["notices"] = len(documents[NOTICES])

    ok = (
        not invalid
        and not semantic_errors
        and not shown_offenders
        and not documents["dead_letters"]
    )
    if require_reviewed and reviewed_offenders:
        ok = False

    report = {
        "ok": ok,
        "run_dir": str(run_dir),
        "require_reviewed": require_reviewed,
        "counts": counts,
        "invalid_documents": len(invalid),
        "invalid": invalid,
        "semantic_errors": semantic_errors,
        "unverified_shown": len(shown_offenders),
        "unverified_shown_details": shown_offenders,
        "unreviewed_shown": len(reviewed_offenders),
        "unreviewed_shown_details": reviewed_offenders,
        "dead_letters": len(documents["dead_letters"]),
        "overlay_metrics": documents["overlay_metrics"],
    }
    if write:
        target = run_dir / CHECK
        target.write_text(
            json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n",
            encoding="utf-8",
        )
    return report


# ---------------------------------------------------------------------- compare
def _canonical(document: dict, strip: tuple[str, ...]) -> str:
    copy = {key: value for key, value in document.items() if key not in strip}
    return json.dumps(
        copy, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def canonical_documents(run_dir: Path) -> dict[str, list[str]]:
    """All documents of a run with the wall-clock fields removed, in file order."""
    documents = load_run(run_dir)
    canonical: dict[str, list[str]] = {}
    for topic in TOPICS:
        strip = WALL_CLOCK_FIELDS.get(topic, ())
        canonical[topic] = [_canonical(document, strip) for document in documents[topic]]
    canonical["profiles"] = [
        _canonical(profile, ()) for profile in documents["profiles"]
    ]
    canonical["notices"] = [_canonical(notice, ()) for notice in documents[NOTICES]]
    canonical["dead_letters"] = [
        _canonical(record, ()) for record in documents["dead_letters"]
    ]
    return canonical


def compare_runs(first: Path, second: Path, *, limit: int = 20) -> dict[str, Any]:
    """Prove two runs are identical apart from wall-clock fields."""
    a, b = canonical_documents(first), canonical_documents(second)
    differences: list[dict] = []
    for topic in sorted(set(a) | set(b)):
        left, right = a.get(topic, []), b.get(topic, [])
        if left == right:
            continue
        if len(left) != len(right):
            differences.append(
                {"topic": topic, "kind": "count", "a": len(left), "b": len(right)}
            )
            continue
        for index, (one, two) in enumerate(zip(left, right, strict=False)):
            if one != two:
                differences.append(
                    {"topic": topic, "kind": "document", "index": index}
                )
                if len(differences) >= limit:
                    break
        if len(differences) >= limit:
            break
    return {
        "identical": not differences,
        "first": str(first),
        "second": str(second),
        "differences": differences[:limit],
    }


# ---------------------------------------------------------------------- cli
def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="check_run", description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=ROOT / "out" / "demo" / "run")
    parser.add_argument("--compare", type=Path, help="second run directory for determinism")
    parser.add_argument(
        "--no-require-reviewed",
        action="store_true",
        help="debug only: do not gate on unreviewed non-English text",
    )
    parser.add_argument("--no-write", action="store_true", help="do not write check_run.json")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.compare is not None:
        comparison = compare_runs(args.run_dir, args.compare)
        print(
            "check_run: determinism",
            "PASS" if comparison["identical"] else "FAIL",
            f"({args.run_dir} vs {args.compare})",
        )
        for difference in comparison["differences"]:
            print("  ", difference)
        return 0 if comparison["identical"] else 1
    report = check_run(
        args.run_dir,
        require_reviewed=not args.no_require_reviewed,
        write=not args.no_write,
    )
    print(
        "check_run:",
        "PASS" if report["ok"] else "FAIL",
        json.dumps(
            {
                "counts": report["counts"],
                "invalid_documents": report["invalid_documents"],
                "semantic_errors": len(report["semantic_errors"]),
                "unverified_shown": report["unverified_shown"],
                "unreviewed_shown": report["unreviewed_shown"],
                "dead_letters": report["dead_letters"],
            },
            sort_keys=True,
            allow_nan=False,
        ),
    )
    for message in report["semantic_errors"][:10]:
        print("  FAIL", message)
    for item in report["unverified_shown_details"][:10]:
        print("  FAIL unverified", item)
    for item in report["unreviewed_shown_details"][:10]:
        print("  FAIL unreviewed", item)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
