"""Task 5 review: match state builder (requirements 3.1 and 3.2).

These tests are independent of ``services/stats/tests/test_state.py``. The ones that
fail on the reviewed commit pin a boundary-refresh defect; the passing ones pin
contract behaviour that the lane suite currently leaves to a single fixture case.
"""

from __future__ import annotations

import concurrent.futures
import copy
import json

import pytest
import stats_ref
import validate as contracts
from stats import MatchStateBuilder, StatsDocumentError, StatsRequestError, StatsService
from support import MATCH_ID, VALID, load_json, match, team

from receipts_common.store import MemoryStore

MATCH_STATE_TEAM_METRICS = [
    "goals",
    "shots",
    "xg",
    "possession_pct",
    "control_index",
    "pressures",
    "ppda",
]
MATCH_STATE_MATCH_METRICS = ["max_ball_speed_kmh"]


# --------------------------------------------------------------------------- helpers
def load_store() -> MemoryStore:
    store = MemoryStore()
    for kind in ("claims", "verdicts"):
        for doc in load_json(VALID / f"{kind}.json"):
            store.append(kind, doc)
    return store


def match_state_requests() -> list[dict]:
    return [
        {"subject": team("t_ngt"), "metrics": MATCH_STATE_TEAM_METRICS},
        {"subject": team("t_ald"), "metrics": MATCH_STATE_TEAM_METRICS},
        {"subject": match(), "metrics": MATCH_STATE_MATCH_METRICS},
    ]


def event_like(base: list[dict], source_seq: int, seq: int, match_time_ms: int, **changes):
    """Copy a contract-valid fixture event and retarget its envelope."""
    event = copy.deepcopy(base[source_seq - 1])
    event.update(
        {
            "event_id": f"ev_{seq:07d}",
            "seq": seq,
            "match_time_ms": match_time_ms,
            **changes,
        }
    )
    return event


def stream_with_second_half(base: list[dict]) -> list[dict]:
    """Fixture through half time, then a late pass, second half and final whistle."""
    events = copy.deepcopy(base)
    events.append(event_like(base, 4, 17, 2_820_000, type="pass", period=1))
    events.append(
        event_like(
            base,
            2,
            18,
            2_820_000,
            type="period_start",
            period=2,
            payload={"home_attacking_towards": "-x"},
        )
    )
    events.append(event_like(base, 4, 19, 2_850_000, type="pass", period=2))
    events.append(
        event_like(
            base,
            16,
            20,
            5_700_000,
            type="period_end",
            period=2,
            payload={"added_time_ms": 0, "is_final": True},
        )
    )
    events.append(event_like(base, 4, 21, 5_700_000, type="pass", period=2))
    return events


def stream_with_away_goal(base: list[dict]) -> list[dict]:
    """Replace the home goal with an away goal at the same clock time."""
    events = copy.deepcopy(base[:14])
    events.append(
        event_like(
            base,
            15,
            15,
            20_500,
            team_id="t_ald",
            player_id="p_211",
            period=1,
        )
    )
    events.append(event_like(base, 16, 16, 2_820_000, period=1))
    return events


def claim_template() -> dict:
    return copy.deepcopy(load_json(VALID / "claims.json")[0])


def verified_verdict_template() -> dict:
    return copy.deepcopy(
        next(v for v in load_json(VALID / "verdicts.json") if v["status"] == "verified")
    )


def rejected_verdict_template() -> dict:
    return copy.deepcopy(
        next(v for v in load_json(VALID / "verdicts.json") if v["status"] == "rejected")
    )


def claim(
    claim_id: str,
    salience: float,
    *,
    as_of_seq: int = 16,
    match_id: str = MATCH_ID,
    supersedes: str | None = None,
) -> dict:
    doc = claim_template()
    doc.update(
        {
            "claim_id": claim_id,
            "match_id": match_id,
            "as_of_seq": as_of_seq,
            "salience": salience,
        }
    )
    doc.pop("supersedes", None)
    if supersedes is not None:
        doc["supersedes"] = supersedes
    return doc


def verdict(
    claim_id: str,
    status: str = "verified",
    *,
    attempt: int = 1,
    match_id: str = MATCH_ID,
) -> dict:
    doc = (
        verified_verdict_template()
        if status == "verified"
        else rejected_verdict_template()
    )
    doc.update(
        {
            # One id per (claim, attempt), still matching ^vd_[0-9]{7}$.
            "verdict_id": f"vd_{int(claim_id[3:]) * 10 + attempt:07d}",
            "claim_id": claim_id,
            "match_id": match_id,
            "attempt": attempt,
            "status": status,
        }
    )
    return doc


def store_with(claims: list[dict], verdicts: list[dict]) -> MemoryStore:
    store = MemoryStore()
    for doc in claims:
        store.append("claims", doc)
    for doc in verdicts:
        store.append("verdicts", doc)
    return store


def state_snapshot(service: StatsService, state: dict) -> dict:
    """The snapshot the state cites, requested with the whole-match request."""
    return service.snapshot(
        MATCH_ID,
        state["as_of_seq"],
        {"from_ms": 0, "to_ms": service.match_time_ms(state["as_of_seq"])},
        match_state_requests(),
    )


# ----------------------------------------------------------------- 3.2: event not ingested
def test_on_event_refuses_a_boundary_event_that_is_not_in_the_stream(fixture_events):
    """A period_end delivered for seq 15 must not build a state for the goal at seq 15."""
    service = StatsService(fixture_events, store=load_store())
    builder = MatchStateBuilder(service, service.store)
    fake = {
        "type": "period_end",
        "seq": 15,
        "match_id": MATCH_ID,
        "match_time_ms": 20_500,
        "payload": {"added_time_ms": 0, "is_final": False},
    }
    with pytest.raises(StatsRequestError):
        builder.on_event(fake)


def test_on_event_refuses_a_boundary_event_from_another_match(fixture_events):
    service = StatsService(fixture_events, store=load_store())
    builder = MatchStateBuilder(service, service.store)
    fake = {
        "type": "period_end",
        "seq": 16,
        "match_id": "other-match-01",
        "match_time_ms": 2_820_000,
        "payload": {"added_time_ms": 120_000, "is_final": True},
    }
    with pytest.raises(StatsRequestError):
        builder.on_event(fake)


def test_on_event_refuses_a_boundary_type_for_a_different_stream_event(fixture_events):
    service = StatsService(fixture_events, store=load_store())
    builder = MatchStateBuilder(service, service.store)
    # seq 10 is a tracking frame at 8000 ms, not a boundary.
    fake = {
        "type": "period_start",
        "seq": 10,
        "match_id": MATCH_ID,
        "match_time_ms": 8_000,
        "payload": {"home_attacking_towards": "-x"},
    }
    with pytest.raises(StatsRequestError):
        builder.on_event(fake)


# --------------------------------------------------------------------------- 3.1: status
def test_status_after_second_half_start_and_after_later_events(fixture_events):
    events = stream_with_second_half(fixture_events)
    service = StatsService(events, store=load_store())
    assert service.match_state(MATCH_ID, 16)["status"] == "half_time"
    # A later non-boundary event does not restart the match.
    assert service.match_state(MATCH_ID, 17)["status"] == "half_time"
    # The second-half period_start makes it live again.
    assert service.match_state(MATCH_ID, 18)["status"] == "live"
    assert service.match_state(MATCH_ID, 19)["status"] == "live"
    # The final period_end is full time, and a later pass does not undo it.
    assert service.match_state(MATCH_ID, 20)["status"] == "full_time"
    assert service.match_state(MATCH_ID, 21)["status"] == "full_time"


def test_duplicate_period_end_uses_the_latest_boundary(fixture_events):
    events = copy.deepcopy(fixture_events)
    events.append(
        event_like(
            fixture_events,
            16,
            17,
            2_820_001,
            type="period_end",
            period=1,
            payload={"added_time_ms": 120_000, "is_final": True},
        )
    )
    service = StatsService(events, store=load_store())
    assert service.match_state(MATCH_ID, 17)["status"] == "full_time"


# --------------------------------------------------------------------------- 3.2: boundary refresh
def test_builder_refreshes_on_second_half_start_and_final_whistle(fixture_events):
    events = stream_with_second_half(fixture_events)
    service = StatsService(events, store=load_store())
    builder = MatchStateBuilder(service, service.store)

    assert builder.on_event(events[15])["status"] == "half_time"
    assert builder.on_event(events[16]) is None  # pass, not a boundary
    second_half = builder.on_event(events[17])  # period_start at 2,820,000 ms
    assert second_half is not None
    assert second_half["as_of_seq"] == 18
    assert second_half["status"] == "live"
    final = builder.on_event(events[19])  # final period_end
    assert final is not None
    assert final["as_of_seq"] == 20
    assert final["status"] == "full_time"
    assert builder.on_event(events[20]) is None  # pass after the final whistle

    on_request = builder.build(19)
    assert on_request["as_of_seq"] == 19
    assert on_request["status"] == "live"


def test_builder_replay_is_idempotent(fixture_events):
    events = stream_with_second_half(fixture_events)
    service = StatsService(events, store=load_store())
    builder = MatchStateBuilder(service, service.store)
    first = builder.on_event(events[19])
    second = builder.on_event(events[19])
    assert second == first
    assert second["snapshot_id"] == first["snapshot_id"]


@pytest.mark.parametrize("seq", [None, True, 16.0, "16"])
def test_on_event_rejects_a_non_integer_boundary_seq(fixture_events, seq):
    service = StatsService(fixture_events, store=load_store())
    builder = MatchStateBuilder(service, service.store)
    with pytest.raises(ValueError):
        builder.on_event({"type": "period_end", "seq": seq, "match_id": MATCH_ID})


@pytest.mark.parametrize("seq", [0, 17, -1])
def test_on_event_rejects_a_boundary_seq_outside_the_stream(fixture_events, seq):
    service = StatsService(fixture_events, store=load_store())
    builder = MatchStateBuilder(service, service.store)
    with pytest.raises(StatsRequestError):
        builder.on_event({"type": "period_end", "seq": seq, "match_id": MATCH_ID})


# --------------------------------------------------------------------------- 3.1: score
def test_score_is_as_of_the_requested_event(fixture_events):
    service = StatsService(fixture_events, store=load_store())
    before_goal = service.match_state(MATCH_ID, 14)
    after_goal = service.match_state(MATCH_ID, 15)
    assert before_goal["score"] == [
        {"team_id": "t_ngt", "goals": 0},
        {"team_id": "t_ald", "goals": 0},
    ]
    assert after_goal["score"] == [
        {"team_id": "t_ngt", "goals": 1},
        {"team_id": "t_ald", "goals": 0},
    ]
    assert all(type(row["goals"]) is int for row in after_goal["score"])
    assert contracts.check_match_state(
        before_goal,
        fixture_events,
        load_json(VALID / "claims.json"),
        load_json(VALID / "verdicts.json"),
        [state_snapshot(service, before_goal)],
    ) == []


def test_score_attributes_an_away_goal_to_the_away_team(fixture_events):
    events = stream_with_away_goal(fixture_events)
    service = StatsService(events, store=MemoryStore())
    state = service.match_state(MATCH_ID, 16)
    assert state["score"] == [
        {"team_id": "t_ngt", "goals": 0},
        {"team_id": "t_ald", "goals": 1},
    ]
    assert contracts.validate_match_state(state) == []


# --------------------------------------------------------------------------- 3.1: key moments
def test_key_moments_cap_at_twelve_and_tie_break_by_claim_id(fixture_events):
    claims = [
        claim(f"cl_00001{i:02d}", 0.01 * i) for i in range(1, 16)
    ]
    # Give three claims the same salience, deliberately out of id order in the store.
    for doc in claims:
        if doc["claim_id"] in ("cl_0000101", "cl_0000107", "cl_0000110"):
            doc["salience"] = 0.5
    verdicts = [verdict(doc["claim_id"]) for doc in claims]
    store = store_with(claims, verdicts)
    service = StatsService(fixture_events, store=store)
    state = service.match_state(MATCH_ID, 16)
    ids = [row["claim_id"] for row in state["key_moments"]]
    assert len(ids) == 12
    assert ids == [
        "cl_0000101",
        "cl_0000107",
        "cl_0000110",
        "cl_0000115",
        "cl_0000114",
        "cl_0000113",
        "cl_0000112",
        "cl_0000111",
        "cl_0000109",
        "cl_0000108",
        "cl_0000106",
        "cl_0000105",
    ]
    assert [row["rank"] for row in state["key_moments"]] == list(range(1, 13))
    assert contracts.check_match_state(
        state,
        fixture_events,
        store.list_documents("claims", MATCH_ID),
        store.list_documents("verdicts", MATCH_ID),
        [state_snapshot(service, state)],
    ) == []


def test_key_moments_exclude_newer_unverified_superseded_rejected_and_other_match(
    fixture_events,
):
    store = store_with(
        [
            claim("cl_0000101", 0.9),
            claim("cl_0000102", 0.8, as_of_seq=17),
            claim("cl_0000103", 0.7),
            claim("cl_0000104", 0.6),
            claim("cl_0000105", 0.5, supersedes="cl_0000104"),
            claim("cl_0000106", 0.4, match_id="other-match-01"),
            claim("cl_0000107", 0.3),
        ],
        [
            verdict("cl_0000101"),
            verdict("cl_0000102"),
            # cl_0000103 has no verdict: unverified.
            verdict("cl_0000104"),
            verdict("cl_0000105"),
            verdict("cl_0000106", match_id="other-match-01"),
            # cl_0000107 is verified first, then rejected on the latest attempt.
            verdict("cl_0000107", status="verified", attempt=1),
            verdict("cl_0000107", status="rejected", attempt=2),
        ],
    )
    service = StatsService(fixture_events, store=store)
    state = service.match_state(MATCH_ID, 16)
    # cl_0000104 is superseded by cl_0000105; cl_0000105 is the eligible rewrite.
    assert [row["claim_id"] for row in state["key_moments"]] == [
        "cl_0000101",
        "cl_0000105",
    ]
    assert contracts.check_match_state(
        state,
        fixture_events,
        store.list_documents("claims", MATCH_ID),
        store.list_documents("verdicts", MATCH_ID),
        [state_snapshot(service, state)],
    ) == []


def test_key_moments_use_the_latest_verdict_attempt(fixture_events):
    store = store_with(
        [claim("cl_0000101", 0.9), claim("cl_0000102", 0.8)],
        [
            verdict("cl_0000101", status="rejected", attempt=1),
            verdict("cl_0000101", status="verified", attempt=2),
            verdict("cl_0000102", status="verified", attempt=1),
            verdict("cl_0000102", status="rejected", attempt=2),
        ],
    )
    service = StatsService(fixture_events, store=store)
    state = service.match_state(MATCH_ID, 16)
    assert [row["claim_id"] for row in state["key_moments"]] == ["cl_0000101"]


def test_key_moments_are_empty_with_an_empty_store(fixture_events):
    service = StatsService(fixture_events, store=MemoryStore())
    state = service.match_state(MATCH_ID, 16)
    assert state["key_moments"] == []
    assert contracts.validate_match_state(state) == []


# ------------------------------------------------------------- 3.1: whole-match snapshot
def test_whole_match_snapshot_is_as_of_the_requested_event(fixture_events):
    service = StatsService(fixture_events, store=load_store())
    for as_of_seq in (4, 8, 14, 15, 16):
        state = service.match_state(MATCH_ID, as_of_seq)
        snapshot = state_snapshot(service, state)
        assert state["snapshot_id"] == snapshot["snapshot_id"]
        assert snapshot["as_of_seq"] == as_of_seq
        assert snapshot["window"] == {
            "from_ms": 0,
            "to_ms": service.match_time_ms(as_of_seq),
        }
        assert contracts.validate_snapshot(snapshot) == []
        assert contracts.check_snapshots([snapshot], fixture_events) == []
        assert contracts.check_match_state(
            state,
            fixture_events,
            load_json(VALID / "claims.json"),
            load_json(VALID / "verdicts.json"),
            [snapshot],
        ) == []


def test_whole_match_snapshot_values_come_from_stats_ref(fixture_events):
    service = StatsService(fixture_events, store=load_store())
    state = service.match_state(MATCH_ID, 16)
    snapshot = state_snapshot(service, state)
    ctx = stats_ref.StatsContext(fixture_events, 16)
    window = {"from_ms": 0, "to_ms": 2_820_000}
    for entity in snapshot["entities"]:
        for metric, value in entity["metrics"].items():
            expected = ctx.metric(entity["subject"], metric, window)
            assert expected is not None
            assert abs(expected - value) <= 6e-5


def test_snapshot_id_is_reused_for_the_exact_request_and_changes_with_as_of(
    fixture_events,
):
    service = StatsService(fixture_events, store=load_store())
    prebuilt = service.snapshot(
        MATCH_ID, 16, {"from_ms": 0, "to_ms": 2_820_000}, match_state_requests()
    )
    state = service.match_state(MATCH_ID, 16)
    assert state["snapshot_id"] == prebuilt["snapshot_id"]
    assert service.match_state(MATCH_ID, 16)["snapshot_id"] == prebuilt["snapshot_id"]
    other = service.match_state(MATCH_ID, 15)
    assert other["snapshot_id"] != prebuilt["snapshot_id"]


def test_fixture_state_is_reproduced_byte_for_byte(fixture_events, fixture_snapshots):
    service = StatsService(fixture_events, store=load_store())
    for as_of_seq, to_ms, subjects in [
        (15, 20_500, [
            {"subject": team("t_ngt"), "metrics": MATCH_STATE_TEAM_METRICS[:-1]},
            {"subject": team("t_ald"), "metrics": MATCH_STATE_TEAM_METRICS[:-1]},
        ]),
        (10, 8_000, [
            {
                "subject": {"entity_type": "player", "entity_id": "p_205"},
                "metrics": ["pressures", "tackles_won", "top_speed_kmh"],
            }
        ]),
        (15, 20_500, [
            {"subject": team("t_ngt"), "metrics": ["control_index"]},
            {"subject": team("t_ald"), "metrics": ["control_index"]},
        ]),
    ]:
        service.snapshot(MATCH_ID, as_of_seq, {"from_ms": 0, "to_ms": to_ms}, subjects)
    state = service.match_state(MATCH_ID, 16)
    assert json.dumps(state, indent=2) + "\n" == (
        VALID / "match_state.json"
    ).read_text(encoding="utf-8")
    assert state["snapshot_id"] == fixture_snapshots[3]["snapshot_id"]


# --------------------------------------------------------------------------- store failures
def test_mutation_between_eligible_claims_and_list_documents_fails_closed(fixture_events):
    inner = load_store()

    class MutatingStore:
        def eligible_claims(self, match_id, as_of_seq):
            result = inner.eligible_claims(match_id, as_of_seq)
            inner._docs["verdicts"] = [
                doc
                for doc in inner._docs["verdicts"]
                if doc["claim_id"] != "cl_0000001"
            ]
            return result

        def list_documents(self, kind, match_id=None):
            return inner.list_documents(kind, match_id)

    service = StatsService(fixture_events, store=MutatingStore())
    with pytest.raises(StatsDocumentError):
        service.match_state(MATCH_ID, 16)


def test_a_store_that_leaks_another_match_fails_closed(fixture_events):
    inner = load_store()
    inner.append(
        "claims",
        claim("cl_0000199", 0.99, match_id="other-match-01"),
    )
    inner.append(
        "verdicts",
        verdict("cl_0000199", match_id="other-match-01"),
    )

    class LeakyStore:
        def eligible_claims(self, match_id, as_of_seq):
            return inner.eligible_claims(match_id, as_of_seq)

        def list_documents(self, kind, match_id=None):
            # Deliberately ignores the match filter, so the validator sees a
            # different eligible list from the builder's key moments.
            return inner.list_documents(kind)

    service = StatsService(fixture_events, store=LeakyStore())
    with pytest.raises(StatsDocumentError):
        service.match_state(MATCH_ID, 16)


def test_a_store_that_returns_a_future_claim_fails_closed(fixture_events):
    inner = store_with(
        [claim("cl_0000101", 0.9, as_of_seq=17)],
        [verdict("cl_0000101")],
    )

    class FutureStore:
        def eligible_claims(self, match_id, as_of_seq):
            # Ignore the as-of filter and return the future claim.
            return inner.eligible_claims(match_id, 99)

        def list_documents(self, kind, match_id=None):
            return inner.list_documents(kind, match_id)

    service = StatsService(fixture_events, store=FutureStore())
    with pytest.raises(StatsDocumentError):
        service.match_state(MATCH_ID, 16)


def test_validate_match_state_gate_is_load_bearing(fixture_events, monkeypatch):
    service = StatsService(fixture_events, store=load_store())
    monkeypatch.setattr(
        contracts, "validate_match_state", lambda doc: ["forced schema failure"]
    )
    with pytest.raises(StatsDocumentError, match="invalid match state"):
        service.match_state(MATCH_ID, 16)


def test_check_match_state_gate_is_load_bearing(fixture_events, monkeypatch):
    service = StatsService(fixture_events, store=load_store())
    monkeypatch.setattr(
        contracts, "check_match_state", lambda *args, **kwargs: ["forced check failure"]
    )
    with pytest.raises(StatsDocumentError, match="inconsistent match state"):
        service.match_state(MATCH_ID, 16)


# --------------------------------------------------------------------------- builder API
def test_builder_with_its_own_store_and_service_without_one(fixture_events):
    service = StatsService(fixture_events)
    builder = MatchStateBuilder(service, load_store())
    state = builder.build(16)
    assert state["snapshot_id"] == "snap_0000001"
    assert [row["claim_id"] for row in state["key_moments"]] == [
        "cl_0000001",
        "cl_0000005",
        "cl_0000002",
        "cl_0000003",
    ]


def test_builder_requires_a_store_and_rejects_another_match(fixture_events):
    service = StatsService(fixture_events)
    with pytest.raises(StatsRequestError, match="store"):
        MatchStateBuilder(service).build(16)
    with pytest.raises(StatsRequestError):
        MatchStateBuilder(service, load_store()).build(16, match_id="other-match-01")


def test_builder_ignores_non_boundary_events_and_rejects_malformed_ones(fixture_events):
    service = StatsService(fixture_events, store=load_store())
    builder = MatchStateBuilder(service, service.store)
    assert builder.on_event(fixture_events[14]) is None  # goal
    assert builder.on_event(fixture_events[9]) is None  # tracking frame
    assert builder.on_event(fixture_events[1]) is None  # period_start at 0 ms
    with pytest.raises(ValueError):
        builder.on_event("not a mapping")
    with pytest.raises(ValueError):
        builder.on_event({"type": "period_end", "seq": None})


# ---------------------------------------------------------- determinism and concurrency
def test_two_fresh_services_produce_the_same_state(fixture_events):
    first = StatsService(fixture_events, store=load_store()).match_state(MATCH_ID, 16)
    second = StatsService(fixture_events, store=load_store()).match_state(MATCH_ID, 16)
    assert first == second


def test_concurrent_builds_share_one_snapshot_id(fixture_events):
    service = StatsService(fixture_events, store=load_store())

    def build(_: int) -> dict:
        return service.match_state(MATCH_ID, 16)

    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(build, range(64)))
    assert len({json.dumps(state, sort_keys=True) for state in results}) == 1
    assert len({state["snapshot_id"] for state in results}) == 1
