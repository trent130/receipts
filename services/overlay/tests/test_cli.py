from __future__ import annotations

import json

import validate
from overlay.cli import main


def test_cli_compiles_fixture_and_writes_validated_artifacts(fixture_docs, tmp_path):
    root = tmp_path
    paths = {}
    for name in ("events", "claims", "verdicts", "snapshots", "profiles"):
        filename = {
            "events": "match_stream.jsonl",
            "claims": "claims.json",
            "verdicts": "verdicts.json",
            "snapshots": "snapshots.json",
            "profiles": "profiles.json",
        }[name]
        source = root.parent / filename
        source.write_text(json.dumps(fixture_docs[name]), encoding="utf-8")
        paths[name] = source
    events_path = root / "events.jsonl"
    events_path.write_text(
        "\n".join(json.dumps(item) for item in fixture_docs["events"]) + "\n",
        encoding="utf-8",
    )
    out = root / "overlays.jsonl"
    metrics = root / "metrics.json"

    code = main(
        [
            "compile",
            "--events",
            str(events_path),
            "--claims",
            str(paths["claims"]),
            "--verdicts",
            str(paths["verdicts"]),
            "--snapshots",
            str(paths["snapshots"]),
            "--profiles",
            str(paths["profiles"]),
            "--compiled-at",
            "2026-10-14T10:00:00.000Z",
            "--out",
            str(out),
            "--metrics-out",
            str(metrics),
        ]
    )

    assert code == 0
    overlays = validate.load_jsonl(out)
    assert overlays
    assert (
        validate.check_overlays(
            overlays,
            fixture_docs["claims"],
            fixture_docs["events"],
            fixture_docs["verdicts"],
            snapshots=fixture_docs["snapshots"],
            profiles=fixture_docs["profiles"],
        )
        == []
    )
    report = json.loads(metrics.read_text(encoding="utf-8"))
    assert report["shown_unverified_claims"] == 0
    assert report["latency_ms"]
