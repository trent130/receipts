"""Acceptance harness for lane agents (spec 04 task 11).

Runs the demo match end to end offline: records cassettes with a deterministic
scripted provider, validates every emitted document, replays twice and compares the
canonical output byte for byte, then injects judge-down, model-timeout and
crash-restart faults and checks the invariants (no duplicate documents, no
unverified claim eligible, failed work is recorded, not dropped).

Run with: ``python -m agents.acceptance --workdir out/acceptance``
"""

from __future__ import annotations

import argparse
import json
import shutil
import statistics
import sys
from pathlib import Path

import validate as contracts

from receipts_common import jsonio
from receipts_common.bus import LocalEventBus
from receipts_common.llm import CassetteStore, LLMClient
from receipts_common.store import MemoryStore

from .ids import ClaimIdAllocator
from .narrator import Narrator
from .pipeline import AgentPipeline, PipelineRun
from .recap import RecapEditor
from .recovery import CircuitBreaker, WorkQueue
from .scripted import ScriptedProvider
from .translator import Translator
from .verifier import ContractVerifier

ROOT = Path(__file__).resolve().parents[4]
VALID = ROOT / "contracts" / "examples" / "valid"
MODELS = {"narrator": "narrator", "translator": "translator", "recap_editor": "recap"}


def load_json(name: str):
    return jsonio.load_file(VALID / name)


def load_events() -> list[dict]:
    return [
        jsonio.loads(line)
        for line in (VALID / "match_stream.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def canonical(run: PipelineRun) -> str:
    return json.dumps(
        {
            "claims": sorted(run.claims, key=lambda d: d["claim_id"]),
            "verdicts": sorted(run.verdicts, key=lambda d: d["verdict_id"]),
            "translations": [
                {
                    "claim_id": outcome.claim["claim_id"],
                    "accepted": outcome.accepted,
                    "verdicts": [v["status"] for v in outcome.verdicts],
                }
                for outcome in run.translations
            ],
            "recap_claims": run.recap_claims,
            "state": run.state,
            "recap": run.recap,
            "pending": run.pending,
        },
        sort_keys=True,
        ensure_ascii=False,
        allow_nan=False,
    )


def p95(values: list[float]) -> float:
    ordered = sorted(values)
    index = max(0, (len(ordered) * 95 + 99) // 100 - 1)
    return ordered[index]


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def assert_store_invariants(store: MemoryStore, match_id: str, as_of_seq: int) -> None:
    claim_ids = [claim["claim_id"] for claim in store.list_documents("claims", match_id)]
    check(len(claim_ids) == len(set(claim_ids)), "duplicate claim ids in the store")
    verdict_ids = [v["verdict_id"] for v in store.list_documents("verdicts", match_id)]
    check(len(verdict_ids) == len(set(verdict_ids)), "duplicate verdict ids in the store")
    for claim in store.eligible_claims(match_id, as_of_seq):
        latest = store.latest_verdict(claim["claim_id"])
        check(
            latest is not None and latest["status"] == "verified",
            f"unverified claim {claim['claim_id']} is eligible",
        )


def insight_claim(ids: ClaimIdAllocator) -> dict:
    from .analyst import InsightAnalyst

    analyst = InsightAnalyst(MemoryStore(), ids=ids)
    analyst.ingest(load_events(), load_snapshots())
    claim = analyst.propose_claim(
        {
            "assertion": {
                "kind": "event_occurred",
                "event_type": "pressure",
                "subject": {"entity_type": "player", "entity_id": "p_205"},
                "window": {"from_ms": 4000, "to_ms": 6100},
                "attributes": {"forced_turnover": True},
            },
            "evidence": [{"kind": "event", "event_id": "ev_0000006", "role": "primary"}],
            "draft_rendering": "Ali Karimi pressed for 1.8 seconds.",  # unsupported number
            "salience": 0.7,
            "as_of_seq": 8,
        }
    )
    assert "claim_id" in claim
    return claim


def load_snapshots() -> list[dict]:
    return load_json("snapshots.json")


RECAP_PROPOSAL = {
    "assertion": {
        "kind": "metric_comparison",
        "metric": "goals",
        "window": {"from_ms": 0, "to_ms": 2820000},
        "left": {"entity_type": "team", "entity_id": "t_ngt"},
        "right": {"entity_type": "team", "entity_id": "t_ald"},
        "relation": "greater",
        "margin_min": 1,
    },
    "evidence": [{"kind": "seq_range", "from_seq": 1, "to_seq": 16, "role": "primary"}],
    "draft_rendering": "Northgate FC lead Aldermoor United 1-0 at the break.",
    "salience": 0.9,
    "as_of_seq": 16,
}


def make_pipeline(
    workdir: Path,
    mode: str,
    *,
    ids: ClaimIdAllocator | None = None,
    store: MemoryStore | None = None,
    queue: WorkQueue | None = None,
    breaker: CircuitBreaker | None = None,
    script=None,
    cassette: str = "cassette.jsonl",
):
    events, snapshots = load_events(), load_snapshots()
    ids = ids or ClaimIdAllocator()
    store = store or MemoryStore()
    bus = LocalEventBus()
    client = LLMClient(
        mode,
        provider=ScriptedProvider(script),
        cassette=CassetteStore(workdir / cassette),
        models=MODELS,
        max_attempts=1,
    )
    verifier = ContractVerifier(ids)
    pipeline = AgentPipeline(
        store,
        bus,
        verifier,
        ids=ids,
        narrator=Narrator(client, ids=ids),
        translator=Translator(client, store, bus, ids=ids, glossary_dir=ROOT / "config"),
        recap_editor=RecapEditor(store, client, bus, ids=ids, breaker=breaker),
        breaker=breaker,
        work_queue=queue,
    )
    return pipeline, store, events, snapshots


def happy_path(workdir: Path) -> dict:
    cassette_dir = workdir / "happy"
    if cassette_dir.exists():
        shutil.rmtree(cassette_dir)
    cassette_dir.mkdir(parents=True)

    def run_once(mode: str):
        ids = ClaimIdAllocator()
        extra = insight_claim(ids)
        pipeline, store, events, snapshots = make_pipeline(
            cassette_dir, mode, ids=ids, cassette="demo.jsonl"
        )
        run = pipeline.run(
            events,
            snapshots,
            profiles=load_json("profiles.json"),
            recap_profile_id="prof_analyst_en",
            recap_proposal=RECAP_PROPOSAL,
            extra_claims=[extra],
        )
        return run, store, events, snapshots

    recorded, store, events, snapshots = run_once("record")
    cassette = cassette_dir / "demo.jsonl"
    check(cassette.exists() and cassette.stat().st_size > 0, "no cassette was recorded")
    first, _, _, _ = run_once("replay")
    second, _, _, _ = run_once("replay")
    check(canonical(first) == canonical(second), "replay is not deterministic")
    check(canonical(recorded) == canonical(first), "replay differs from the recording")

    claims = store.list_documents("claims")
    verdicts = store.list_documents("verdicts")
    check(recorded.state is not None, "no match state was built")
    check(recorded.recap is not None, "no recap was built")
    check(recorded.recap_claims, "no recap-level claim was verified")
    errors = contracts.validate_all(
        events,
        claims=claims,
        verdicts=verdicts,
        snapshots=snapshots,
        profiles=load_json("profiles.json"),
        state=recorded.state,
        recap=recorded.recap,
    )
    check(not errors, "validator errors: " + "; ".join(errors[:5]))
    assert_store_invariants(store, events[0]["match_id"], len(events))

    fast, narrative = recorded.timings_ms["fast"], recorded.timings_ms["narrative"]
    check(p95(fast) < 1500, f"fast path p95 {p95(fast):.1f} ms misses 6.1")
    check(p95(narrative) < 8000, f"narrative path p95 {p95(narrative):.1f} ms misses 6.2")
    return {
        "claims": len(claims),
        "verdicts": len(verdicts),
        "translations": len(recorded.translations),
        "recap_sections": len(recorded.recap["sections"]),
        "fast_p95_ms": round(p95(fast), 2),
        "fast_median_ms": round(statistics.median(fast), 2),
        "narrative_p95_ms": round(p95(narrative), 2),
        "recap_ms": round(recorded.timings_ms["recap"][0], 2),
    }


def judge_down(workdir: Path) -> dict:
    directory = workdir / "judge-down"
    directory.mkdir(parents=True, exist_ok=True)
    breaker = CircuitBreaker(failure_threshold=1)
    breaker.record_failure()
    ids = ClaimIdAllocator()
    extra = insight_claim(ids)
    queue = WorkQueue()
    pipeline, store, events, snapshots = make_pipeline(
        directory, "record", ids=ids, queue=queue, breaker=breaker, cassette="down.jsonl"
    )

    run = pipeline.run(events, snapshots, extra_claims=[extra])

    check(run.pending, "judge-down run did not mark anything pending")
    check(any("circuit open" in error for error in run.pending), "no circuit-open record")
    check(
        any(error.startswith("recap: circuit open") for error in run.pending),
        "the recap stage was not exercised with the breaker open",
    )
    check(run.recap is None, "a recap was emitted while the breaker was open")
    check(
        all(item.status in {"pending", "done"} for item in queue.items()),
        "work item was dropped",
    )
    assert_store_invariants(store, events[0]["match_id"], len(events))
    return {"pending": len(run.pending), "work_items": len(queue.items())}


def model_timeout(workdir: Path) -> dict:
    directory = workdir / "model-timeout"
    directory.mkdir(parents=True, exist_ok=True)
    ids = ClaimIdAllocator()
    extra = insight_claim(ids)
    queue = WorkQueue()
    pipeline, store, events, snapshots = make_pipeline(
        directory,
        "record",
        ids=ids,
        queue=queue,
        script={"narrator": [TimeoutError("model timeout"), TimeoutError("model timeout")]},
        cassette="timeout.jsonl",
    )

    run = pipeline.run(events, snapshots, extra_claims=[extra], build_recap=False)

    check(run.pending, "a timed-out model call was not recorded as pending")
    item = next(item for item in queue.items() if item.claim_id == extra["claim_id"])
    check(item.status == "pending", "work item was not released back to the queue")
    check("narrator failed" in (item.last_error or ""), "the failure was not recorded")
    assert_store_invariants(store, events[0]["match_id"], len(events))
    return {"attempts": item.attempts, "last_error": item.last_error}


def crash_restart(workdir: Path) -> dict:
    directory = workdir / "crash-restart"
    directory.mkdir(parents=True, exist_ok=True)
    ids = ClaimIdAllocator()
    extra = insight_claim(ids)
    queue = WorkQueue()
    store = MemoryStore()
    events, snapshots = load_events(), load_snapshots()

    crashing, _, _, _ = make_pipeline(
        directory,
        "record",
        ids=ids,
        store=store,
        queue=queue,
        script={"narrator": [RuntimeError("simulated crash"), RuntimeError("simulated crash")]},
        cassette="crash.jsonl",
    )
    crashed = crashing.run(events, snapshots, extra_claims=[extra], build_recap=False)
    check(crashed.pending, "the crashing run did not report a pending item")

    restarted, _, _, _ = make_pipeline(
        directory,
        "record",
        ids=ClaimIdAllocator(),
        store=store,
        queue=queue,
        cassette="restart.jsonl",
    )
    finished = restarted.run(events, snapshots, extra_claims=[extra], build_recap=False)

    assert_store_invariants(store, events[0]["match_id"], len(events))
    item = next(item for item in queue.items() if item.claim_id == extra["claim_id"])
    check(item.status == "done", f"work item is {item.status} after restart")
    check(not finished.pending, f"restart left pending work: {finished.pending}")
    return {"attempts": item.attempts, "claims": len(store.list_documents("claims"))}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workdir", default="out/acceptance", type=Path)
    args = parser.parse_args(argv)
    args.workdir.mkdir(parents=True, exist_ok=True)
    # Keep spans (requirement 6.3) but do not dump them to the console during acceptance.
    from opentelemetry.sdk.trace import TracerProvider

    from receipts_common.telemetry import configure_telemetry

    configure_telemetry("console", provider=TracerProvider())
    summary = {
        "happy_path": happy_path(args.workdir),
        "judge_down": judge_down(args.workdir),
        "model_timeout": model_timeout(args.workdir),
        "crash_restart": crash_restart(args.workdir),
    }
    print("ACCEPT-AGENTS OK")
    print(json.dumps(summary, indent=2, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
