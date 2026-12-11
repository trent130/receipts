"""Overlay projection: shown documents only, profile-aware, fail closed."""

from __future__ import annotations

import validate as contracts

PROFILE = "prof_analyst_en"


def _overlays(client, profile=PROFILE, demo=None):
    url = f"/matches/ngt-ald-demo01/overlays?profile_id={profile}"
    if demo is not None:
        url += f"&demo={'true' if demo else 'false'}"
    response = client.get(url)
    assert response.status_code == 200, response.text
    return response.json()["overlays"]


def test_only_shown_overlays_are_served(client, world):
    items = _overlays(client)
    ids = [item["overlay"]["overlay_id"] for item in items]
    assert ids == ["ov_0000002", "ov_0000004", "ov_0000005", "ov_0000006"]
    served = {item["overlay"]["overlay_id"] for item in items}
    dropped = {o["overlay_id"] for o in world.overlays if o["disposition"] == "dropped"}
    assert served.isdisjoint(dropped)


def test_every_served_overlay_is_contract_valid(client, world):
    items = _overlays(client)
    for item in items:
        assert not contracts.validate_overlay(item["overlay"])


def test_unverified_overlay_never_appears(client):
    items = _overlays(client)
    for item in items:
        for claim_id in item["overlay"]["source"]["claim_ids"]:
            detail = client.get(f"/matches/ngt-ald-demo01/claims/{claim_id}").json()
            assert detail["verified"] is True


def test_density_filters_by_priority(client):
    # A minimal-density profile only allows priority >= 70.
    profile = client.post(
        "/profiles",
        json={
            "mode": "analyst",
            "lang": "en",
            "favorite_team_ids": [],
            "favorite_player_ids": [],
            "focus": {"kind": "none"},
            "density": "minimal",
        },
    ).json()
    items = _overlays(client, profile["profile_id"])
    assert [item["overlay"]["overlay_id"] for item in items] == ["ov_0000002", "ov_0000005"]
    assert all(item["overlay"]["priority"] >= 70 for item in items)


def test_profile_language_projects_overlay_text(client, world):
    items = _overlays(client, "prof_casual_sw", demo=False)
    assert [item["overlay"]["overlay_id"] for item in items] == ["ov_0000005"]
    assert items[0]["human_reviewed"] is False
    assert items[0]["overlay"]["lang"] == "sw"
    assert items[0]["overlay"]["profile_id"] == "prof_casual_sw"


def test_lower_third_text_is_the_claim_rendering(world):
    import copy

    from api.views import _project_overlay

    profile = next(p for p in world.profiles if p["profile_id"] == "prof_casual_sw")
    overlay = copy.deepcopy(next(o for o in world.overlays if o["overlay_id"] == "ov_0000002"))
    overlay["source"]["claim_ids"] = ["cl_0000001"]
    claim = world.claim("cl_0000001")
    overlay["payload"]["text"] = next(r["text"] for r in claim["renderings"] if r["lang"] == "en")
    item = _project_overlay(world, overlay, profile, demo_mode=False)
    sw = next(r for r in claim["renderings"] if r["lang"] == "sw")
    assert item["overlay"]["payload"]["text"] == sw["text"]
    assert item["human_reviewed"] is False


def test_demo_mode_hides_unreviewed_non_english(client):
    assert _overlays(client, "prof_casual_sw", demo=True) == []
    assert _overlays(client, "prof_casual_sw", demo=False) != []


def test_review_markers_are_exposed(client):
    items = {item["overlay"]["overlay_id"]: item for item in _overlays(client)}
    assert items["ov_0000002"]["human_reviewed"] is False  # en rendering not human reviewed
    assert items["ov_0000004"]["human_reviewed"] is True  # player tag, no text
    assert items["ov_0000005"]["human_reviewed"] is False
    assert items["ov_0000006"]["human_reviewed"] is True


def test_unknown_profile_is_404(client):
    assert client.get("/matches/ngt-ald-demo01/overlays?profile_id=prof_nope").status_code == 404


def test_overlay_order_is_deterministic(client):
    first = _overlays(client)
    second = _overlays(client)
    assert first == second
    assert [item["start_ms"] for item in first] == sorted(item["start_ms"] for item in first)


def test_hud_counts_and_latency(client):
    hud = client.get(f"/matches/ngt-ald-demo01/hud?profile_id={PROFILE}").json()
    counters = hud["counters"]
    assert counters["unverified_shown"] == 0
    assert counters["unverified_shown_claim_ids"] == []
    assert counters["claims_verified"] == 4
    assert counters["claims_rejected"] == 1
    assert counters["claims_rewritten"] == 1
    assert counters["overlays_shown"] == 4
    assert counters["claims_shown"] == 2
    latency = hud["latency"]
    assert latency["count"] == 4
    assert latency["p50_ms"] is not None
    assert latency["p95_ms"] is not None
    assert latency["p95_ms"] >= latency["p50_ms"]
    assert set(latency["stages_p50_ms"]) == {"interpret", "explain", "verify", "render"}
    # event-to-overlay totals from the fixture latency fields: 90, 412, 430, 950 ms
    assert latency["p50_ms"] == 430.0
    assert latency["p95_ms"] == 950.0
    assert latency["last_ms"] == 430.0


def test_latency_percentiles_are_nearest_rank():
    from api.views import latency_stats

    def envelope(overlay_id, start, total_ms):
        return {
            "overlay": {
                "overlay_id": overlay_id,
                "latency": {
                    "event_emitted_at": "2026-10-14T09:00:00.000Z",
                    "compiled_at": f"2026-10-14T09:00:00.{total_ms:03d}Z",
                    "stages_ms": {"interpret": 1, "explain": 1, "verify": 1, "render": 1},
                },
            },
            "start_ms": start,
        }

    stats = latency_stats(
        [envelope("ov_1", 0, 100), envelope("ov_2", 1, 300), envelope("ov_3", 2, 200)]
    )
    assert stats["p50_ms"] == 200.0
    assert stats["p95_ms"] == 300.0
    assert stats["last_ms"] == 200.0


def test_percentile_rank_is_the_same_formula_as_the_web():
    from api.views import latency_stats

    def envelope(overlay_id, start, total_ms):
        return {
            "overlay": {
                "overlay_id": overlay_id,
                "latency": {
                    "event_emitted_at": "2026-10-14T09:00:00.000Z",
                    "compiled_at": f"2026-10-14T09:00:00.{total_ms:03d}Z",
                    "stages_ms": {"interpret": 1, "explain": 1, "verify": 1, "render": 1},
                },
            },
            "start_ms": start,
        }

    # six samples: half-up nearest rank puts p50 at index 3 and p95 at index 5
    stats = latency_stats([envelope(f"ov_{n}", n, n * 100) for n in range(1, 7)])
    assert stats["p50_ms"] == 400.0
    assert stats["p95_ms"] == 600.0
