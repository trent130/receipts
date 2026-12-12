"""Demo injection: deterministic corruption, rejection, rewrite, re-verification."""

from __future__ import annotations

import json
from pathlib import Path

import validate as contracts

COMMON_SCHEMA = Path(__file__).resolve().parents[3] / "contracts" / "schemas" / "common.schema.json"


def _inject(client, **payload):
    response = client.post("/demo/inject", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def test_candidates_are_verified_and_not_superseded(client):
    claims = client.get("/demo/claims").json()["claims"]
    assert [c["claim_id"] for c in claims] == [
        "cl_0000001",
        "cl_0000002",
        "cl_0000003",
        "cl_0000005",
    ]
    assert all(not contracts.validate_claim(c) for c in claims)


def test_operator_vocabulary_matches_the_contract(client):
    common = json.loads(COMMON_SCHEMA.read_text(encoding="utf-8"))
    contract_operators = common["x-corruption-operators"]
    operators = client.get("/demo/operators").json()["operators"]
    assert {o["operator"] for o in operators} <= set(contract_operators)
    for entry in operators:
        assert entry["failure_code"] == contract_operators[entry["operator"]]


def test_inject_default_flow(client):
    result = _inject(client, claim_id="cl_0000001")
    assert result["operator"] == "perturb_value"
    assert result["failure_code"] == "wrong_value"

    corrupted = result["corrupted_claim"]
    original = result["original_claim"]
    assert corrupted["claim_id"] != original["claim_id"]
    assert corrupted["assertion"]["value"] != original["assertion"]["value"]
    assert not contracts.validate_claim(corrupted)

    rejection = result["rejection"]
    assert not contracts.validate_verdict(rejection)
    assert rejection["status"] == "rejected"
    assert rejection["failure_codes"] == ["wrong_value"]
    assert rejection["claim_id"] == corrupted["claim_id"]
    assert rejection["rewrite_hint"] == result["rewrite_hint"]
    assert any(check["status"] == "fail" for check in rejection["checks"])

    rewritten = result["rewritten_claim"]
    assert rewritten["supersedes"] == corrupted["claim_id"]
    assert rewritten["assertion"] == original["assertion"]
    assert not contracts.validate_claim(rewritten)

    verification = result["verification"]
    assert not contracts.validate_verdict(verification)
    assert verification["status"] == "verified"
    assert verification["claim_id"] == rewritten["claim_id"]
    assert verification["failure_codes"] == []
    assert verification["attempt"] > rejection["attempt"]
    assert result["shown"] is False


def test_inject_causal_claim_embellishes_the_rendering(client):
    result = _inject(client, claim_id="cl_0000005")
    assert result["operator"] == "embellish_rendering"
    assert result["failure_code"] == "rendering_adds_detail"
    assert result["corrupted_claim"]["assertion"] == result["original_claim"]["assertion"]
    en = next(r for r in result["corrupted_claim"]["renderings"] if r["lang"] == "en")
    assert "genius" in en["text"]
    assert result["rejection"]["status"] == "rejected"


def test_inject_explicit_operator(client):
    result = _inject(client, claim_id="cl_0000002", operator="swap_player")
    assert result["failure_code"] == "wrong_player"
    assert result["corrupted_claim"]["assertion"]["subject"]["entity_id"] != "p_205"


def test_inject_is_deterministic(client):
    first = _inject(client, claim_id="cl_0000003")
    second = _inject(client, claim_id="cl_0000003")
    assert first["corrupted_claim"]["claim_id"] != second["corrupted_claim"]["claim_id"]
    assert first["operator"] == second["operator"]
    assert first["rejection"]["failure_codes"] == second["rejection"]["failure_codes"]
    # ids are unique across injections
    ids = {
        first["corrupted_claim"]["claim_id"],
        second["corrupted_claim"]["claim_id"],
        first["rewritten_claim"]["claim_id"],
        second["rewritten_claim"]["claim_id"],
    }
    assert len(ids) == 4


def test_injected_claims_never_reach_the_overlay_stream(client):
    for claim_id in ("cl_0000001", "cl_0000005"):
        _inject(client, claim_id=claim_id)
    injections = client.get("/demo/injections").json()["injections"]
    injected = {
        claim["claim_id"]
        for injection in injections
        for claim in (injection["corrupted_claim"], injection["rewritten_claim"])
    }
    assert len(injected) == 4
    items = client.get("/matches/ngt-ald-demo01/overlays?profile_id=prof_analyst_en").json()[
        "overlays"
    ]
    served = {cid for item in items for cid in item["overlay"]["source"]["claim_ids"]}
    served |= {
        metric["claim_id"]
        for item in items
        if item["overlay"]["kind"] == "stat_card"
        for metric in item["overlay"]["payload"]["metrics"]
    }
    assert served.isdisjoint(injected)
    hud = client.get("/matches/ngt-ald-demo01/hud?profile_id=prof_analyst_en").json()
    assert hud["counters"]["unverified_shown"] == 0


def test_inject_rejects_unknown_inputs(client):
    assert client.post("/demo/inject", json={"claim_id": "cl_9999999"}).status_code == 404
    assert client.post("/demo/inject", json={"operator": "make_it_up"}).status_code == 422
    # perturb_value cannot corrupt an event claim
    assert (
        client.post(
            "/demo/inject", json={"claim_id": "cl_0000002", "operator": "perturb_value"}
        ).status_code
        == 422
    )


# ------------------------------------------------------------------ lifecycle
def test_demo_start_is_idempotent_and_starts_the_replay(client, clock):
    payload = {"match_id": "ngt-ald-demo01", "minutes": 2, "speed": 20}
    first = client.post("/demo/start", json=payload)
    assert first.status_code == 200, first.text
    session = first.json()
    assert session["status"] == "running"
    assert session["match_id"] == "ngt-ald-demo01"
    assert session["minutes"] == 2
    assert session["speed"] == 20.0

    clock.sleep(1.0)
    second = client.post("/demo/start", json=payload)
    assert second.status_code == 200
    assert second.json()["session_id"] == session["session_id"]
    assert second.json()["position_ms"] == 20_000
    assert client.get("/demo/session").json()["session"] == second.json()


def test_demo_start_defaults_to_the_fixture_match(client):
    session = client.post("/demo/start").json()
    assert session["match_id"] == "ngt-ald-demo01"
    assert session["minutes"] == 2
    assert session["speed"] == 20.0


def test_demo_start_conflicts_with_a_different_run(client):
    assert client.post("/demo/start", json={"minutes": 2}).status_code == 200
    response = client.post("/demo/start", json={"minutes": 5})
    assert response.status_code == 409
    assert client.get("/demo/session").json()["session"]["minutes"] == 2


def test_demo_start_validates_every_field_and_creates_no_session_on_failure(client):
    assert client.post("/demo/start", json={"match_id": "nope"}).status_code == 404
    for payload in (
        {"minutes": 0},
        {"minutes": 1000},
        {"minutes": "2"},
        {"minutes": True},
        {"speed": 7},
        {"speed": True},
        {"extra": 1},
    ):
        assert client.post("/demo/start", json=payload).status_code == 422, payload
    assert client.get("/demo/session").json() == {"session": None}
    assert client.get("/replay").json()["playing"] is False


def test_demo_stop_pauses_and_is_idempotent(client):
    assert client.post("/demo/stop").status_code == 409
    client.post("/demo/start", json={})
    stopped = client.post("/demo/stop")
    assert stopped.status_code == 200
    assert stopped.json()["status"] == "stopped"
    assert stopped.json()["playing"] is False
    assert client.post("/demo/stop").json() == stopped.json()
    assert client.get("/replay").json()["playing"] is False


def test_health_and_metrics_keep_working_after_demo_start(client):
    assert client.get("/healthz").json() == {"status": "ok"}
    client.post("/demo/start", json={})
    text = client.get("/metrics").text
    for topic in ("events", "snapshots", "claims", "verdicts", "overlays", "matchstate", "recaps"):
        assert f'receipts_documents_published_total{{topic="{topic}"}}' in text
    assert "receipts_documents_rejected_total" in text
