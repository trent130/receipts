"""Every document the API emits validates against the contracts, deterministically."""

from __future__ import annotations

import validate as contracts


def _get(client, url):
    response = client.get(url)
    assert response.status_code == 200, (url, response.text)
    return response.json()


def test_every_emitted_document_is_contract_valid(client):
    events = _get(client, "/matches/ngt-ald-demo01/events")["events"]
    assert all(not contracts.validate_event(e) for e in events)

    claims = _get(client, "/matches/ngt-ald-demo01/claims")["claims"]
    assert all(not contracts.validate_claim(c) for c in claims)

    for claim in claims:
        detail = _get(client, f"/matches/ngt-ald-demo01/claims/{claim['claim_id']}")
        assert not contracts.validate_claim(detail["claim"])
        assert not contracts.validate_verdict(detail["latest_verdict"])

    assert not contracts.validate_match_state(_get(client, "/matches/ngt-ald-demo01/state"))
    assert not contracts.validate_recap(_get(client, "/matches/ngt-ald-demo01/recap?demo=false"))

    for profile in _get(client, "/profiles")["profiles"]:
        assert not contracts.validate_profile(profile)
        for item in _get(
            client,
            f"/matches/ngt-ald-demo01/overlays?profile_id={profile['profile_id']}&demo=false",
        )["overlays"]:
            assert not contracts.validate_overlay(item["overlay"])


def test_demo_documents_are_contract_valid(client):
    injection = client.post("/demo/inject", json={"claim_id": "cl_0000001"}).json()
    assert not contracts.validate_claim(injection["corrupted_claim"])
    assert not contracts.validate_claim(injection["rewritten_claim"])
    assert not contracts.validate_verdict(injection["rejection"])
    assert not contracts.validate_verdict(injection["verification"])


def test_read_endpoints_are_deterministic(client):
    urls = [
        "/health",
        "/matches",
        "/matches/ngt-ald-demo01/events",
        "/matches/ngt-ald-demo01/claims",
        "/matches/ngt-ald-demo01/claims/cl_0000001",
        "/matches/ngt-ald-demo01/state",
        "/matches/ngt-ald-demo01/recap?demo=false",
        "/matches/ngt-ald-demo01/overlays?profile_id=prof_analyst_en",
        "/matches/ngt-ald-demo01/hud?profile_id=prof_analyst_en",
        "/profiles",
        "/demo/claims",
        "/demo/operators",
    ]
    for url in urls:
        assert client.get(url).content == client.get(url).content, url


def test_replay_state_excludes_wall_clock_from_rest_documents(client):
    body = client.get("/replay").json()
    assert set(body) == {"playing", "speed", "position_ms", "duration_ms"}
