"""REST endpoints: documents are contract-valid and fail closed."""

from __future__ import annotations

import validate as contracts

from api.fixtures import latest_verdicts


def test_health(client):
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["mode"] == "fixture"
    assert body["match_id"] == "ngt-ald-demo01"
    assert body["demo_mode"] is True


def test_cors_allows_the_local_web_origin(client):
    response = client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "*"


def test_matches(client):
    matches = client.get("/matches").json()
    assert [m["match_id"] for m in matches] == ["ngt-ald-demo01"]
    assert matches[0]["duration_ms"] == 2_820_000


def test_events_endpoint(client, world):
    body = client.get("/matches/ngt-ald-demo01/events?since_seq=10").json()
    assert [e["seq"] for e in body["events"]] == list(range(11, 17))
    assert all(not contracts.validate_event(e) for e in body["events"])


def test_unknown_match_is_404(client):
    assert client.get("/matches/nope/events").status_code == 404
    assert client.get("/matches/nope/state").status_code == 404


def test_state_is_valid_and_verified_only(client, world):
    state = client.get("/matches/ngt-ald-demo01/state").json()
    assert not contracts.validate_match_state(state)
    assert state["status"] == "half_time"
    assert [m["claim_id"] for m in state["key_moments"]] == [
        "cl_0000001",
        "cl_0000005",
        "cl_0000002",
        "cl_0000003",
    ]
    assert [m["rank"] for m in state["key_moments"]] == [1, 2, 3, 4]
    latest = latest_verdicts(world.verdicts)
    assert all(latest[m["claim_id"]]["status"] == "verified" for m in state["key_moments"])


def test_claims_endpoint_returns_raw_claims(client, world):
    body = client.get("/matches/ngt-ald-demo01/claims").json()
    assert [c["claim_id"] for c in body["claims"]] == [c["claim_id"] for c in world.claims]
    assert all(not contracts.validate_claim(c) for c in body["claims"])


def test_verdicts_endpoint_returns_raw_verdicts(client, world):
    body = client.get("/matches/ngt-ald-demo01/verdicts").json()
    assert [v["verdict_id"] for v in body["verdicts"]] == [v["verdict_id"] for v in world.verdicts]
    assert all(not contracts.validate_verdict(v) for v in body["verdicts"])


def test_claim_detail_verified(client):
    detail = client.get("/matches/ngt-ald-demo01/claims/cl_0000001").json()
    assert detail["verified"] is True
    assert detail["usable"] is True
    assert detail["latest_verdict"]["status"] == "verified"
    assert detail["verifier_version"] == "0.1.0"
    assert detail["recomputed_value"] == 0.31
    assert detail["lineage"] == []


def test_claim_detail_rejected_and_rewritten(client):
    detail = client.get("/matches/ngt-ald-demo01/claims/cl_0000004").json()
    assert detail["verified"] is False
    assert detail["usable"] is False
    assert detail["recomputed_value"] is None
    relations = {item["claim_id"]: item["relation"] for item in detail["lineage"]}
    assert relations == {
        "cl_0000002": "depends_on",
        "cl_0000003": "depends_on",
        "cl_0000005": "superseded_by",
    }
    rewritten = client.get("/matches/ngt-ald-demo01/claims/cl_0000005").json()
    assert {item["claim_id"]: item["relation"] for item in rewritten["lineage"]} == {
        "cl_0000002": "depends_on",
        "cl_0000003": "depends_on",
        "cl_0000004": "supersedes",
    }
    assert len(rewritten["verdict_history"]) == 1


def test_unknown_claim_is_404(client):
    assert client.get("/matches/ngt-ald-demo01/claims/cl_9999999").status_code == 404


def test_replay_control_roundtrip(client, clock):
    assert client.get("/replay").json()["playing"] is False
    body = client.post("/replay", json={"action": "speed", "speed": 20}).json()
    assert body["speed"] == 20
    body = client.post("/replay", json={"action": "seek", "match_time_ms": 12_000}).json()
    assert body["position_ms"] == 12_000
    clock.now += 1.0
    assert client.get("/replay").json()["position_ms"] == 12_000
    body = client.post("/replay", json={"action": "play"}).json()
    assert body["playing"] is True
    clock.now += 1.0
    assert client.get("/replay").json()["position_ms"] == 32_000
    assert client.post("/replay", json={"action": "pause"}).json()["playing"] is False


def test_replay_control_rejects_bad_input(client):
    assert client.post("/replay", json={"action": "rewind"}).status_code == 422
    assert client.post("/replay", json={"action": "speed", "speed": 2}).status_code == 422
    assert (
        client.post("/replay", json={"action": "seek", "match_time_ms": "soon"}).status_code == 422
    )
    assert client.post("/replay", json={"action": "seek", "match_time_ms": True}).status_code == 422
    assert client.post("/replay", json={"action": "speed", "speed": True}).status_code == 422


def test_profiles_are_seeded(client):
    profiles = client.get("/profiles").json()["profiles"]
    assert [p["profile_id"] for p in profiles] == ["prof_analyst_en", "prof_casual_sw"]
    assert all(not contracts.validate_profile(p) for p in profiles)


def test_profile_selection_matches_identical_preferences(client):
    existing = client.get("/profiles").json()["profiles"][0]
    request = {k: v for k, v in existing.items() if k not in ("schema_version", "profile_id")}
    created = client.post("/profiles", json=request).json()
    assert created == existing


def test_profile_creation_is_deterministic(client):
    request = {
        "mode": "broadcaster",
        "lang": "fr",
        "favorite_team_ids": ["t_ngt"],
        "favorite_player_ids": ["p_110"],
        "focus": {"kind": "player", "player_id": "p_110"},
        "density": "standard",
    }
    first = client.post("/profiles", json=request).json()
    second = client.post("/profiles", json=request).json()
    assert first["profile_id"] == "prof_broadcaster_fr"
    assert first == second
    assert not contracts.validate_profile(first)


def test_profile_rejects_invalid_documents(client):
    assert client.post("/profiles", json={"mode": "cinema"}).status_code == 422
    bad_team = {
        "mode": "casual",
        "lang": "en",
        "favorite_team_ids": ["t_zzz"],
        "favorite_player_ids": [],
        "focus": {"kind": "none"},
        "density": "standard",
    }
    response = client.post("/profiles", json=bad_team)
    assert response.status_code == 422
    assert "t_zzz" in response.json()["detail"]


def test_profile_id_conflict_does_not_overwrite(client):
    seeded = client.get("/profiles").json()["profiles"][0]
    changed = {**seeded, "lang": "fr"}
    response = client.post("/profiles", json=changed)
    assert response.status_code == 409
    assert "prof_analyst_en" in response.json()["detail"]
    again = next(
        p
        for p in client.get("/profiles").json()["profiles"]
        if p["profile_id"] == "prof_analyst_en"
    )
    assert again == seeded
    # resubmitting the same preferences under the same id is idempotent
    assert client.post("/profiles", json=seeded).json() == seeded


def test_recap_default_profile(client):
    recap = client.get("/matches/ngt-ald-demo01/recap?profile_id=prof_analyst_en&demo=false").json()
    assert not contracts.validate_recap(recap)
    assert [s["heading"] for s in recap["sections"]] == ["numbers", "turning_point"]
    assert recap["lang"] == "en"


def test_recap_unknown_kind_is_404(client):
    assert client.get("/matches/ngt-ald-demo01/recap?kind=full_time").status_code == 404


def test_recap_fails_closed_when_no_section_survives(client):
    response = client.get("/matches/ngt-ald-demo01/recap?profile_id=prof_casual_sw")
    assert response.status_code == 409


def test_recap_projects_swahili_when_not_in_demo_mode(client):
    recap = client.get("/matches/ngt-ald-demo01/recap?profile_id=prof_casual_sw&demo=false").json()
    assert recap["lang"] == "sw"
    assert recap["profile_id"] == "prof_casual_sw"
    assert [s["heading"] for s in recap["sections"]] == ["numbers"]
    assert (
        recap["sections"][0]["text"]
        == "Nafasi ya kwanza ya Northgate, sekunde 20 baada ya kuanza, ilikuwa na xG ya 0.31."
    )


def test_recap_unknown_profile_is_404(client):
    assert client.get("/matches/ngt-ald-demo01/recap?profile_id=prof_nope").status_code == 404
