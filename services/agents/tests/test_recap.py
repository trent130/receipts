"""Match state and Recap Editor tests (requirements 7.1, 7.2)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import stats_ref
import validate as contracts
from agents.ids import ClaimIdAllocator
from agents.recap import RecapEditor
from agents.state import build_match_state
from agents.verifier import ContractVerifier

from receipts_common.bus import LocalEventBus
from receipts_common.io import ContractViolation
from receipts_common.llm import CassetteStore, LLMClient
from receipts_common.llm.testing import FakeLiveProvider
from receipts_common.store import MemoryStore

ROOT = Path(__file__).resolve().parents[3]
VALID = ROOT / "contracts" / "examples" / "valid"


def fixture(name: str):
    return json.loads((VALID / name).read_text(encoding="utf-8"))


def fixture_events() -> list[dict]:
    return [
        json.loads(line)
        for line in (VALID / "match_stream.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def loaded_store() -> MemoryStore:
    store = MemoryStore()
    for claim in fixture("claims.json"):
        store.append("claims", claim)
    for verdict in fixture("verdicts.json"):
        store.append("verdicts", verdict)
    return store


def make_editor(tmp_path, responses):
    store = loaded_store()
    client = LLMClient(
        "record",
        provider=FakeLiveProvider(responses),
        cassette=CassetteStore(tmp_path / "recap.jsonl"),
        models={"recap_editor": "test-recap"},
        max_attempts=1,
    )
    return RecapEditor(store, client, LocalEventBus(), ids=ClaimIdAllocator())


def test_match_state_builder_reproduces_the_contract_fixture():
    state = build_match_state(
        fixture_events(),
        fixture("snapshots.json"),
        fixture("claims.json"),
        fixture("verdicts.json"),
        16,
    )

    assert state == fixture("match_state.json")
    assert contracts.check_match_state(
        state, fixture_events(), fixture("claims.json"), fixture("verdicts.json"),
        fixture("snapshots.json"),
    ) == []


def test_match_state_builder_fails_closed_without_a_whole_match_snapshot():
    with pytest.raises(ValueError, match="no whole-match snapshot"):
        build_match_state(
            fixture_events(),
            fixture("snapshots.json"),
            fixture("claims.json"),
            fixture("verdicts.json"),
            14,
        )


WHOLE_MATCH_TEAM_METRICS = (
    "goals",
    "shots",
    "xg",
    "possession_pct",
    "control_index",
    "pressures",
    "ppda",
)


def make_whole_match_snapshot(events: list[dict], as_of_seq: int, snapshot_id="snap_0000099"):
    """A whole-match snapshot computed by the frozen reference engine (test fixture)."""
    now = events[as_of_seq - 1]["match_time_ms"]
    window = {"from_ms": 0, "to_ms": now}
    context = stats_ref.StatsContext(events, as_of_seq)
    entities = []
    for team in events[0]["payload"]["teams"]:
        subject = {"entity_type": "team", "entity_id": team["team_id"]}
        metrics = {}
        for metric in WHOLE_MATCH_TEAM_METRICS:
            value = context.metric(subject, metric, window)
            if value is not None:
                metrics[metric] = value
        entities.append({"subject": subject, "metrics": metrics})
    subject = {"entity_type": "match", "entity_id": events[0]["match_id"]}
    metrics = {}
    value = context.metric(subject, "max_ball_speed_kmh", window)
    if value is not None:
        metrics["max_ball_speed_kmh"] = value
    entities.append({"subject": subject, "metrics": metrics})
    return {
        "schema_version": "1.0.0",
        "snapshot_id": snapshot_id,
        "match_id": events[0]["match_id"],
        "as_of_seq": as_of_seq,
        "stats_engine_version": stats_ref.STATS_ENGINE_VERSION,
        "window": window,
        "entities": entities,
    }


def test_period_boundary_state_reuses_the_stream_snapshot_without_a_provider():
    calls: list[int] = []
    state = build_match_state(
        fixture_events(),
        fixture("snapshots.json"),
        fixture("claims.json"),
        fixture("verdicts.json"),
        16,
        whole_match_snapshot=lambda as_of: calls.append(as_of) or {},
    )

    assert calls == []
    assert state["status"] == "half_time"
    assert state["snapshot_id"] == "snap_0000004"


def test_mid_match_cut_builds_state_from_a_validated_provider_snapshot():
    events = fixture_events()
    claims, verdicts = fixture("claims.json"), fixture("verdicts.json")
    calls: list[int] = []

    def provider(as_of_seq: int) -> dict:
        calls.append(as_of_seq)
        return make_whole_match_snapshot(events, as_of_seq)

    state = build_match_state(events, [], claims, verdicts, 14, whole_match_snapshot=provider)

    assert calls == [14]
    assert state["as_of_seq"] == 14
    assert state["snapshot_id"] == "snap_0000099"
    assert contracts.validate_match_state(state) == []
    assert (
        contracts.check_match_state(
            state,
            events,
            claims,
            verdicts,
            [make_whole_match_snapshot(events, 14)],
        )
        == []
    )


def test_provider_snapshot_for_another_as_of_is_rejected():
    events = fixture_events()
    with pytest.raises(ContractViolation, match="as_of_seq"):
        build_match_state(
            events,
            [],
            fixture("claims.json"),
            fixture("verdicts.json"),
            14,
            whole_match_snapshot=lambda _: make_whole_match_snapshot(events, 15),
        )


def test_provider_snapshot_with_the_wrong_window_is_rejected():
    events = fixture_events()
    snapshot = make_whole_match_snapshot(events, 14)
    snapshot["window"] = {"from_ms": 0, "to_ms": 9999}
    with pytest.raises(ContractViolation, match="window"):
        build_match_state(
            events,
            [],
            fixture("claims.json"),
            fixture("verdicts.json"),
            14,
            whole_match_snapshot=lambda _: snapshot,
        )


def test_provider_snapshot_that_fails_the_snapshot_validator_is_rejected():
    events = fixture_events()
    snapshot = make_whole_match_snapshot(events, 14)
    snapshot["entities"][0]["metrics"]["goals"] = 99.0
    with pytest.raises(ContractViolation, match="goals"):
        build_match_state(
            events,
            [],
            fixture("claims.json"),
            fixture("verdicts.json"),
            14,
            whole_match_snapshot=lambda _: snapshot,
        )


def test_provider_that_cannot_build_a_snapshot_fails_the_state_closed():
    def provider(_: int) -> dict:
        raise RuntimeError("stats is unreachable")

    with pytest.raises(RuntimeError, match="unreachable"):
        build_match_state(
            fixture_events(),
            [],
            fixture("claims.json"),
            fixture("verdicts.json"),
            14,
            whole_match_snapshot=provider,
        )


def test_provider_must_return_a_document():
    with pytest.raises(ContractViolation, match="did not return a document"):
        build_match_state(
            fixture_events(),
            [],
            fixture("claims.json"),
            fixture("verdicts.json"),
            14,
            whole_match_snapshot=lambda _: None,  # type: ignore[arg-type,return-value]
        )


def test_recap_editor_joins_verified_renderings_and_retries_on_invalid_selection(tmp_path):
    editor = make_editor(
        tmp_path,
        [
            {"sections": [{"heading": "numbers", "claim_ids": ["cl_0000999"]}]},
            {"sections": [{"heading": "numbers", "claim_ids": ["cl_0000001"]}]},
        ],
    )
    state = fixture("match_state.json")

    recap = editor.build(
        state,
        events=fixture_events(),
        profiles=fixture("profiles.json"),
        profile_id="prof_analyst_en",
    )

    assert recap is not None
    assert contracts.validate_recap(recap) == []
    assert contracts.check_recap(
        recap, fixture("claims.json"), fixture("verdicts.json"), fixture_events(), state
    ) == []
    claim_one = next(c for c in fixture("claims.json") if c["claim_id"] == "cl_0000001")
    english = next(r["text"] for r in claim_one["renderings"] if r["lang"] == "en")
    assert recap["sections"] == [
        {"heading": "numbers", "claim_ids": ["cl_0000001"], "text": english}
    ]
    assert len(editor.calls) == 2


def test_recap_editor_returns_nothing_when_selection_stays_invalid(tmp_path):
    editor = make_editor(
        tmp_path,
        [
            {"sections": [{"heading": "numbers", "claim_ids": ["cl_0000999"]}]},
            {"sections": [{"heading": "numbers", "claim_ids": ["cl_0000998"]}]},
        ],
    )

    recap = editor.build(fixture("match_state.json"), events=fixture_events())

    assert recap is None


def test_recap_editor_refuses_to_recap_a_live_match(tmp_path):
    editor = make_editor(tmp_path, [])
    state = dict(fixture("match_state.json"), status="live")

    recap, errors = editor.propose_recap(
        [{"heading": "result", "claim_ids": ["cl_0000001"]}],
        state=state,
        events=fixture_events(),
        claims=fixture("claims.json"),
        verdicts=fixture("verdicts.json"),
    )

    assert recap is None
    assert "recap needs" in errors[0]


def test_recap_level_claim_must_pass_the_verifier_before_it_is_stored(tmp_path):
    editor = make_editor(tmp_path, [])
    events, snapshots = fixture_events(), fixture("snapshots.json")
    proposal = {
        "assertion": {
            "kind": "metric_value",
            "subject": {"entity_type": "team", "entity_id": "t_ngt"},
            "metric": "xg",
            "window": {"from_ms": 0, "to_ms": 20500},
            "op": "gte",
            "value": 0.25,
        },
        "evidence": [{"kind": "event", "event_id": "ev_0000015", "role": "primary"}],
        "draft_rendering": "Northgate FC created 0.31 xG.",
        "salience": 0.5,
        "as_of_seq": 15,
    }

    claim = editor.propose_claim(
        proposal, verifier=ContractVerifier(editor.ids), events=events, snapshots=snapshots
    )

    assert claim is not None
    assert claim["produced_by"]["agent"] == "recap_editor"
    assert editor.store.latest_verdict(claim["claim_id"])["status"] == "verified"
    assert editor.store.list_documents("claims")[-1] == claim

    rejected = dict(
        proposal,
        assertion=dict(proposal["assertion"], op="lt"),  # 0.31 is not below 0.25
        draft_rendering="Northgate FC created 9.9 xG.",
    )
    before = len(editor.store.list_documents("claims"))
    assert (
        editor.propose_claim(
            rejected,
            verifier=ContractVerifier(editor.ids),
            events=events,
            snapshots=snapshots,
        )
        is None
    )
    assert len(editor.store.list_documents("claims")) == before


def test_recap_editor_rejects_a_verdict_for_another_claim(tmp_path):
    editor = make_editor(tmp_path, [])
    events, snapshots = fixture_events(), fixture("snapshots.json")

    class MislabeledVerifier(ContractVerifier):
        def verify(self, claim, *, attempt, events, snapshots):
            verdict = super().verify(
                claim, attempt=attempt, events=events, snapshots=snapshots
            )
            verdict["claim_id"] = "cl_9999999"
            return verdict

    proposal = {
        "assertion": {
            "kind": "metric_value",
            "subject": {"entity_type": "team", "entity_id": "t_ngt"},
            "metric": "xg",
            "window": {"from_ms": 0, "to_ms": 20500},
            "op": "gte",
            "value": 0.25,
        },
        "evidence": [{"kind": "event", "event_id": "ev_0000015", "role": "primary"}],
        "draft_rendering": "Northgate FC created 0.31 xG.",
        "salience": 0.5,
        "as_of_seq": 15,
    }
    before = len(editor.store.list_documents("claims"))

    with pytest.raises(ContractViolation, match="does not belong"):
        editor.propose_claim(
            proposal,
            verifier=MislabeledVerifier(editor.ids),
            events=events,
            snapshots=snapshots,
        )
    assert len(editor.store.list_documents("claims")) == before
