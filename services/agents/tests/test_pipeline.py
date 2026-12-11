"""Match pipeline tests: fixture-first end-to-end, determinism and latency (6.x, 8.1)."""

from __future__ import annotations

import json
import statistics

import validate as contracts
from agents.ids import ClaimIdAllocator
from agents.narrator import Narrator
from agents.pipeline import AgentPipeline
from agents.recap import RecapEditor
from agents.recovery import CircuitBreaker
from agents.scripted import ScriptedProvider
from agents.translator import Translator
from agents.verifier import ContractVerifier
from helpers import load_events, load_snapshots

from receipts_common.bus import LocalEventBus
from receipts_common.llm import CassetteStore, LLMClient
from receipts_common.store import MemoryStore

MODELS = {"narrator": "n", "translator": "t", "recap_editor": "r"}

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


def insight_claim(ids: ClaimIdAllocator) -> dict:
    """An analyst-style claim with an en-only, deliberately unsupported draft rendering."""
    from agents.analyst import InsightAnalyst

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
            "draft_rendering": "Ali Karimi pressed for 1.8 seconds.",
            "salience": 0.7,
            "as_of_seq": 8,
        }
    )
    assert "claim_id" in claim
    return claim


def make_pipeline(
    tmp_path,
    mode: str,
    *,
    script=None,
    ids=None,
    breaker=None,
    max_workers=1,
    cassette_name="pipeline.jsonl",
):
    events, snapshots = load_events(), load_snapshots()
    ids = ids or ClaimIdAllocator()
    store, bus = MemoryStore(), LocalEventBus()
    client = LLMClient(
        mode,
        provider=ScriptedProvider(script),
        cassette=CassetteStore(tmp_path / cassette_name),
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
        translator=Translator(client, store, bus, ids=ids, glossary_dir="config"),
        recap_editor=RecapEditor(store, client, bus, ids=ids, breaker=breaker),
        breaker=breaker,
        max_workers=max_workers,
    )
    return pipeline, store, bus, events, snapshots


def canonical(run) -> str:
    payload = {
        "claims": sorted(run.claims, key=lambda d: d["claim_id"]),
        "verdicts": sorted(run.verdicts, key=lambda d: d["verdict_id"]),
        "state": run.state,
        "recap": run.recap,
    }
    return json.dumps(payload, sort_keys=True, ensure_ascii=False)


def run_once(tmp_path, mode: str, cassette_name: str = "pipeline.jsonl"):
    """Identical fresh id sequence for every run, so replay keys are reproducible."""
    ids = ClaimIdAllocator()
    extra = insight_claim(ids)
    pipeline, store, bus, events, snapshots = make_pipeline(
        tmp_path, mode, ids=ids, cassette_name=cassette_name
    )
    run = pipeline.run(events, snapshots, extra_claims=[extra])
    return run, store, extra


def test_pipeline_runs_end_to_end_on_the_demo_fixture_and_replays_identically(tmp_path):
    recorded, _, extra = run_once(tmp_path, "record")

    assert recorded.abandonments == []
    assert recorded.recap is not None
    assert recorded.state is not None
    assert recorded.timings_ms["fast"] and recorded.timings_ms["narrative"]
    assert recorded.timings_ms["translate"]
    # The narrative claim was rejected once (bad draft) and rewritten.
    narrative_claim = next(
        c for c in recorded.claims if c["claim_id"] == extra["claim_id"]
    )
    assert any(
        v["claim_id"] == narrative_claim["claim_id"] and v["status"] == "rejected"
        for v in recorded.verdicts
    )

    first_run, _, _ = run_once(tmp_path, "replay")
    second_run, _, _ = run_once(tmp_path, "replay")

    assert canonical(first_run) == canonical(second_run) == canonical(recorded)


def test_pipeline_output_passes_the_validator(tmp_path):
    events, snapshots = load_events(), load_snapshots()
    ids = ClaimIdAllocator()
    extra = insight_claim(ids)
    pipeline, store, bus, _, _ = make_pipeline(tmp_path, "record", ids=ids)

    run = pipeline.run(events, snapshots, extra_claims=[extra])

    claims = store.list_documents("claims")
    verdicts = store.list_documents("verdicts")
    errors = contracts.validate_all(
        events,
        claims=claims,
        verdicts=verdicts,
        snapshots=snapshots,
        state=run.state,
        recap=run.recap,
    )
    assert errors == []
    # Every claim that can be shown has a verified latest verdict.
    for claim in store.eligible_claims(events[0]["match_id"], len(events)):
        assert store.latest_verdict(claim["claim_id"])["status"] == "verified"


def test_fast_and_narrative_paths_meet_their_latency_tiers_in_replay(tmp_path):
    events, snapshots = load_events(), load_snapshots()
    ids = ClaimIdAllocator()
    extra = insight_claim(ids)
    pipeline, _, _, _, _ = make_pipeline(tmp_path, "record", ids=ids)

    run = pipeline.run(events, snapshots, extra_claims=[extra])

    def p95(values: list[float]) -> float:
        ordered = sorted(values)
        return ordered[max(0, (len(ordered) * 95 + 99) // 100 - 1)]

    assert p95(run.timings_ms["fast"]) < 1500
    assert p95(run.timings_ms["narrative"]) < 8000
    assert statistics.median(run.timings_ms["fast"]) < 1500


def test_open_breaker_marks_the_recap_pending_instead_of_crashing(tmp_path):
    events, snapshots = load_events(), load_snapshots()
    breaker = CircuitBreaker(failure_threshold=1)
    breaker.record_failure()
    ids = ClaimIdAllocator()
    claim = insight_claim(ids)
    pipeline, store, bus, _, _ = make_pipeline(tmp_path, "record", ids=ids, breaker=breaker)

    run = pipeline.run(events, snapshots, extra_claims=[claim])

    assert run.recap is None
    assert any(error.startswith("recap: circuit open") for error in run.pending)


def test_every_pipeline_stage_emits_a_span(tmp_path):
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
        InMemorySpanExporter,
    )

    from receipts_common.telemetry import configure_telemetry

    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    configure_telemetry("console", provider=provider)

    events, snapshots = load_events(), load_snapshots()
    ids = ClaimIdAllocator()
    extra = insight_claim(ids)
    pipeline, _, _, _, _ = make_pipeline(tmp_path, "record", ids=ids)
    pipeline.run(
        events, snapshots, extra_claims=[extra], recap_proposal=RECAP_PROPOSAL
    )

    spans = exporter.get_finished_spans()
    names = {span.name for span in spans}
    assert {"interpret", "explain", "verify", "translate", "recap_claim", "recap"} <= names
    explain = [span for span in spans if span.name == "explain"]
    assert explain and all(span.attributes.get("claim_id") for span in explain)
    translate = [span for span in spans if span.name == "translate"]
    assert translate and all(span.attributes.get("claim_id") for span in translate)


def test_concurrent_pipeline_run_processes_claims(tmp_path):
    events, snapshots = load_events(), load_snapshots()
    ids = ClaimIdAllocator()
    extra = insight_claim(ids)
    pipeline, store, _, _, _ = make_pipeline(
        tmp_path, "record", ids=ids, max_workers=2
    )

    run = pipeline.run(events, snapshots, extra_claims=[extra])

    assert run.timings_ms["concurrent"]
    claims = store.list_documents("claims")
    verdicts = store.list_documents("verdicts")
    assert {claim["claim_id"] for claim in claims} >= {
        claim["claim_id"] for claim in run.claims
    }
    assert len({verdict["verdict_id"] for verdict in verdicts}) == len(verdicts)
    assert (
        contracts.validate_all(
            events,
            claims=claims,
            verdicts=verdicts,
            snapshots=snapshots,
            state=run.state,
            recap=run.recap,
        )
        == []
    )
    for claim in store.eligible_claims(events[0]["match_id"], len(events)):
        assert store.latest_verdict(claim["claim_id"])["status"] == "verified"
