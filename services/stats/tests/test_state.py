"""Task 5: match state builder (requirements 3.1 and 3.2)."""

from __future__ import annotations

import copy
import json

import pytest
import validate as contracts
from stats import MatchStateBuilder, StatsDocumentError, StatsRequestError, StatsService
from support import MATCH_ID, VALID, load_json, match, team

from receipts_common.store import MemoryStore

TEAM_METRICS = ["goals", "shots", "xg", "possession_pct", "control_index", "pressures"]
MATCH_STATE_TEAM_METRICS = [*TEAM_METRICS, "ppda"]


def load_store() -> MemoryStore:
    store = MemoryStore()
    for kind in ("claims", "verdicts"):
        for doc in load_json(VALID / f"{kind}.json"):
            store.append(kind, doc)
    return store


def fixture_snapshot_requests() -> list[tuple[int, int, list[dict]]]:
    return [
        (15, 20500, [
            {"subject": team("t_ngt"), "metrics": TEAM_METRICS},
            {"subject": team("t_ald"), "metrics": TEAM_METRICS},
        ]),
        (10, 8000, [
            {"subject": {"entity_type": "player", "entity_id": "p_205"},
             "metrics": ["pressures", "tackles_won", "top_speed_kmh"]},
        ]),
        (15, 20500, [
            {"subject": team("t_ngt"), "metrics": ["control_index"]},
            {"subject": team("t_ald"), "metrics": ["control_index"]},
        ]),
        (16, 2820000, [
            {"subject": team("t_ngt"), "metrics": MATCH_STATE_TEAM_METRICS},
            {"subject": team("t_ald"), "metrics": MATCH_STATE_TEAM_METRICS},
            {"subject": match(), "metrics": ["max_ball_speed_kmh"]},
        ]),
    ]


def make_service(events, store=None) -> StatsService:
    return StatsService(events, store=store)


def test_match_state_reproduces_the_example_byte_for_byte(
    fixture_events, fixture_snapshots
):
    store = load_store()
    service = make_service(fixture_events, store)
    requests = fixture_snapshot_requests()
    for as_of_seq, to_ms, subjects in requests[:3]:
        service.snapshot(
            MATCH_ID, as_of_seq, {"from_ms": 0, "to_ms": to_ms}, subjects
        )

    state = service.match_state(MATCH_ID, 16)
    expected = (VALID / "match_state.json").read_text(encoding="utf-8")
    assert json.dumps(state, indent=2) + "\n" == expected
    assert state == load_json(VALID / "match_state.json")

    snapshot = service.snapshot(
        MATCH_ID, 16, {"from_ms": 0, "to_ms": 2820000}, requests[3][2]
    )
    assert state["snapshot_id"] == snapshot["snapshot_id"] == "snap_0000004"
    assert snapshot == fixture_snapshots[3]


def test_match_state_passes_the_schema_and_semantic_validators(fixture_events):
    store = load_store()
    service = make_service(fixture_events, store)
    state = service.match_state(MATCH_ID, 16)
    snapshot = service.snapshot(
        MATCH_ID,
        16,
        {"from_ms": 0, "to_ms": 2820000},
        fixture_snapshot_requests()[3][2],
    )
    claims = load_json(VALID / "claims.json")
    verdicts = load_json(VALID / "verdicts.json")
    assert contracts.validate_match_state(state) == []
    assert contracts.check_match_state(
        state, fixture_events, claims, verdicts, [snapshot]
    ) == []
    assert contracts.check_snapshots([snapshot], fixture_events) == []


def test_status_is_live_at_play_and_boundary_statuses_after_period_end(fixture_events):
    store = load_store()
    service = make_service(fixture_events, store)
    live = service.match_state(MATCH_ID, 15)
    assert live["status"] == "live"
    assert live["as_of_seq"] == 15
    assert [row["goals"] for row in live["score"]] == [1, 0]
    assert live["snapshot_id"] == service.snapshot(
        MATCH_ID,
        15,
        {"from_ms": 0, "to_ms": 20500},
        fixture_snapshot_requests()[3][2],
    )["snapshot_id"]

    half_time = service.match_state(MATCH_ID, 16)
    assert half_time["status"] == "half_time"

    final_events = copy.deepcopy(fixture_events)
    final_events[-1]["payload"]["is_final"] = True
    final_service = make_service(final_events, load_store())
    full_time = final_service.match_state(MATCH_ID, 16)
    assert full_time["status"] == "full_time"


def test_whole_match_snapshot_on_demand_at_a_mid_match_cut(fixture_events):
    service = make_service(fixture_events)

    snapshot = service.whole_match_snapshot(MATCH_ID, 14)

    assert snapshot["as_of_seq"] == 14
    assert snapshot["window"] == {"from_ms": 0, "to_ms": 18000}
    assert contracts.validate_snapshot(snapshot) == []
    assert contracts.check_snapshots([snapshot], fixture_events) == []
    again = service.whole_match_snapshot(MATCH_ID, 14)
    assert again["snapshot_id"] == snapshot["snapshot_id"]


def test_whole_match_snapshot_at_a_real_period_boundary(fixture_events):
    service = make_service(fixture_events, load_store())

    snapshot = service.whole_match_snapshot(MATCH_ID, 16)

    assert snapshot["as_of_seq"] == 16
    assert snapshot["window"] == {"from_ms": 0, "to_ms": 2820000}
    assert contracts.check_snapshots([snapshot], fixture_events) == []
    state = service.match_state(MATCH_ID, 16)
    assert state["status"] == "half_time"
    assert state["snapshot_id"] == snapshot["snapshot_id"]


def test_whole_match_snapshot_fails_closed_at_zero_match_time(fixture_events):
    service = make_service(fixture_events)

    with pytest.raises(StatsRequestError):
        service.whole_match_snapshot(MATCH_ID, 1)


def test_score_is_derived_from_stats_ref_and_is_an_integer(fixture_events):
    store = load_store()
    service = make_service(fixture_events, store)
    state = service.match_state(MATCH_ID, 16)
    assert state["score"] == [
        {"team_id": "t_ngt", "goals": 1},
        {"team_id": "t_ald", "goals": 0},
    ]
    assert all(type(row["goals"]) is int for row in state["score"])


def test_key_moments_are_the_top_eligible_claims_from_the_store(fixture_events):
    store = load_store()
    service = make_service(fixture_events, store)
    state = service.match_state(MATCH_ID, 16)
    expected = [
        claim["claim_id"] for claim in store.eligible_claims(MATCH_ID, 16)[:12]
    ]
    assert [row["claim_id"] for row in state["key_moments"]] == expected
    assert [row["rank"] for row in state["key_moments"]] == list(
        range(1, len(expected) + 1)
    )


def test_builder_refreshes_at_period_boundaries_and_on_request(fixture_events):
    store = load_store()
    service = make_service(fixture_events, store)
    builder = MatchStateBuilder(service, store)

    assert builder.on_event(fixture_events[14]) is None  # goal, not a boundary
    boundary = builder.on_event(fixture_events[15])  # period_end
    assert boundary["as_of_seq"] == 16
    assert boundary["status"] == "half_time"

    on_request = builder.build(15)
    assert on_request["as_of_seq"] == 15
    assert on_request["status"] == "live"


def test_builder_refuses_boundary_events_that_do_not_match_the_stream(fixture_events):
    store = load_store()
    service = make_service(fixture_events, store)
    builder = MatchStateBuilder(service, store)
    fakes = [
        {
            "type": "period_end",
            "seq": 15,
            "match_id": MATCH_ID,
            "match_time_ms": 20_500,
            "payload": {"added_time_ms": 0, "is_final": False},
        },
        {
            "type": "period_end",
            "seq": 16,
            "match_id": "other-match-01",
            "match_time_ms": 2_820_000,
            "payload": {"added_time_ms": 120_000, "is_final": True},
        },
        {
            "type": "period_start",
            "seq": 10,
            "match_id": MATCH_ID,
            "match_time_ms": 8_000,
            "payload": {"home_attacking_towards": "-x"},
        },
    ]
    for fake in fakes:
        with pytest.raises(StatsRequestError, match="does not match"):
            builder.on_event(fake)


@pytest.mark.parametrize("seq", [0, -1, 17])
def test_builder_rejects_boundary_seqs_outside_the_stream(fixture_events, seq):
    store = load_store()
    builder = MatchStateBuilder(make_service(fixture_events, store), store)
    with pytest.raises(StatsRequestError):
        builder.on_event({"type": "period_end", "seq": seq})


@pytest.mark.parametrize("seq", [None, "16", 16.0, True])
def test_builder_rejects_non_integer_boundary_seqs(fixture_events, seq):
    store = load_store()
    builder = MatchStateBuilder(make_service(fixture_events, store), store)
    with pytest.raises(ValueError, match="integer"):
        builder.on_event({"type": "period_end", "seq": seq})


def test_a_period_start_at_zero_has_no_valid_whole_match_window(fixture_events):
    store = load_store()
    service = make_service(fixture_events, store)
    builder = MatchStateBuilder(service, store)
    # The opening period_start is at 0 ms; a whole-match snapshot would need the
    # invalid [0, 0] window, so the builder emits nothing rather than a bad state.
    assert builder.on_event(fixture_events[1]) is None
    with pytest.raises(StatsRequestError, match="positive"):
        service.match_state(MATCH_ID, 2)


def test_match_state_is_idempotent_and_reuses_the_snapshot(fixture_events):
    store = load_store()
    service = make_service(fixture_events, store)
    first = service.match_state(MATCH_ID, 16)
    second = service.match_state(MATCH_ID, 16)
    assert second == first
    assert second["snapshot_id"] == first["snapshot_id"]
    assert service.snapshot(
        MATCH_ID,
        16,
        {"from_ms": 0, "to_ms": 2820000},
        fixture_snapshot_requests()[3][2],
    )["snapshot_id"] == first["snapshot_id"]


def test_match_state_requires_a_store_and_valid_as_of(fixture_events):
    service = make_service(fixture_events)
    with pytest.raises(StatsRequestError, match="store"):
        service.match_state(MATCH_ID, 16)
    with pytest.raises(StatsRequestError):
        service.match_state("other-match", 16)
    with pytest.raises(StatsRequestError):
        service.match_state(MATCH_ID, 0)
    with pytest.raises(StatsRequestError):
        service.match_state(MATCH_ID, 17)


def test_a_store_that_disagrees_with_the_validator_fails_closed(fixture_events):
    class BadStore:
        def eligible_claims(self, match_id, as_of_seq):
            return [{"claim_id": "cl_0000001"}]

        def list_documents(self, kind, match_id=None):
            return []

    service = StatsService(fixture_events, store=BadStore())
    with pytest.raises(StatsDocumentError, match="match state"):
        service.match_state(MATCH_ID, 16)
