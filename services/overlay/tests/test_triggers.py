from __future__ import annotations

import copy

import pytest
from overlay.compile import FixedClock, compile_overlays
from overlay.config import OverlayConfig
from overlay.triggers import build_candidates, discover_threshold_notices

STAGES = {"interpret": 1, "explain": 2, "verify": 3, "render": 4}


def compile_fixture(fixture_docs, **overrides):
    kwargs = {
        "events": fixture_docs["events"],
        "claims": fixture_docs["claims"],
        "verdicts": fixture_docs["verdicts"],
        "snapshots": fixture_docs["snapshots"],
        "profiles": fixture_docs["profiles"],
        "clock": FixedClock("2026-10-14T11:00:00.000Z"),
        "stage_timings": STAGES,
    }
    kwargs.update(overrides)
    return compile_overlays(**kwargs)


def candidates_for(fixture_docs, **overrides):
    kwargs = {
        "events": fixture_docs["events"],
        "claims": fixture_docs["claims"],
        "verdicts": fixture_docs["verdicts"],
        "snapshots": fixture_docs["snapshots"],
        "profiles": [fixture_docs["profiles"][0]],
        "config": OverlayConfig(),
    }
    kwargs.update(overrides)
    return build_candidates(**kwargs)



def test_fixture_builds_every_overlay_kind(fixture_docs):
    result = build_candidates(
        events=fixture_docs["events"],
        claims=fixture_docs["claims"],
        verdicts=fixture_docs["verdicts"],
        snapshots=fixture_docs["snapshots"],
        profiles=fixture_docs["profiles"],
        config=OverlayConfig(),
        require_reviewed=False,
    )

    assert {candidate.kind for candidate in result.candidates} == {
        "lower_third",
        "stat_card",
        "momentum_bar",
        "player_tag",
    }
    assert all(
        candidate.profile_id in {"prof_analyst_en", "prof_casual_sw"}
        for candidate in result.candidates
    )


def test_lower_third_copies_rendering_and_provenance(fixture_docs):
    result = build_candidates(
        events=fixture_docs["events"],
        claims=fixture_docs["claims"],
        verdicts=fixture_docs["verdicts"],
        snapshots=fixture_docs["snapshots"],
        profiles=[fixture_docs["profiles"][0]],
        config=OverlayConfig(),
    )
    claim = fixture_docs["claims"][4]
    candidate = next(
        item
        for item in result.candidates
        if item.kind == "lower_third" and item.source["claim_ids"] == ["cl_0000005"]
    )

    assert candidate.payload["text"] == claim["renderings"][0]["text"]
    assert candidate.payload["kicker"] == "why_it_matters"
    assert candidate.payload["highlight_player_ids"] == ["p_205", "p_110"]


def test_stat_card_uses_claim_value_and_registry_unit(fixture_docs):
    result = build_candidates(
        events=fixture_docs["events"],
        claims=fixture_docs["claims"],
        verdicts=fixture_docs["verdicts"],
        snapshots=fixture_docs["snapshots"],
        profiles=[fixture_docs["profiles"][0]],
        config=OverlayConfig(),
    )
    candidate = next(item for item in result.candidates if item.kind == "stat_card")

    assert candidate.source["snapshot_id"] == "snap_0000001"
    assert candidate.payload["metrics"] == [
        {
            "claim_id": "cl_0000001",
            "subject": {"entity_type": "team", "entity_id": "t_ngt"},
            "metric": "xg",
            "value": 0.31,
            "unit": "xg",
        }
    ]


def test_momentum_bar_uses_one_snapshot_index_for_both_teams(fixture_docs):
    result = build_candidates(
        events=fixture_docs["events"],
        claims=fixture_docs["claims"],
        verdicts=fixture_docs["verdicts"],
        snapshots=fixture_docs["snapshots"],
        profiles=[fixture_docs["profiles"][0]],
        config=OverlayConfig(),
    )
    candidates = [item for item in result.candidates if item.kind == "momentum_bar"]

    assert len(candidates) == 1
    assert candidates[0].source["snapshot_id"] == "snap_0000003"
    assert candidates[0].payload["metric"] == "control_index"
    assert candidates[0].payload["values"] == [
        {"team_id": "t_ngt", "value": 62.439},
        {"team_id": "t_ald", "value": 17.561},
    ]


def test_player_tag_is_discovered_from_frame_and_snapshot(fixture_docs):
    notices = discover_threshold_notices(
        fixture_docs["events"], fixture_docs["snapshots"], OverlayConfig()
    )
    speed = next(item for item in notices if item.metric == "speed_kmh")

    assert speed.event_seq == 10
    assert speed.player_id == "p_205"
    assert speed.snapshot_id == "snap_0000002"
    assert speed.observed == 12.4
    assert speed.threshold == 10.0


def test_require_reviewed_omits_unreviewed_non_english_lower_third(fixture_docs):
    result = build_candidates(
        events=fixture_docs["events"],
        claims=fixture_docs["claims"],
        verdicts=fixture_docs["verdicts"],
        snapshots=fixture_docs["snapshots"],
        profiles=[fixture_docs["profiles"][1]],
        config=OverlayConfig(),
        require_reviewed=True,
    )

    assert result.review_omitted > 0
    assert not [
        item
        for item in result.candidates
        if item.kind == "lower_third" and item.profile_id == "prof_casual_sw"
    ]


def test_focus_player_gets_a_plain_name_tag(fixture_docs):
    profile = copy.deepcopy(fixture_docs["profiles"][1])
    profile["density"] = "rich"
    result = build_candidates(
        events=fixture_docs["events"],
        claims=fixture_docs["claims"],
        verdicts=fixture_docs["verdicts"],
        snapshots=fixture_docs["snapshots"],
        profiles=[profile],
        config=OverlayConfig(derive_threshold_notices=False),
    )
    plain = [
        item
        for item in result.candidates
        if item.kind == "player_tag" and item.payload["indicator"] is None
    ]

    assert len(plain) == 1
    assert plain[0].payload["player_id"] == "p_110"
    assert plain[0].trigger_seq == 11


def test_lower_third_kicker_follows_claim_kind(fixture_docs):
    claims = copy.deepcopy(fixture_docs["claims"])
    recap = next(claim for claim in claims if claim["claim_id"] == "cl_0000002")
    recap["produced_by"]["agent"] = "recap_editor"
    result = candidates_for(fixture_docs, claims=claims)
    kickers = {
        candidate.source["claim_ids"][0]: candidate.payload["kicker"]
        for candidate in result.candidates
        if candidate.kind == "lower_third"
    }

    assert kickers["cl_0000003"] == "key_moment"
    assert kickers["cl_0000005"] == "why_it_matters"
    assert kickers["cl_0000002"] == "recap"


def test_stat_card_value_comes_from_the_claim_not_the_snapshot(fixture_docs):
    snapshots = copy.deepcopy(fixture_docs["snapshots"])
    snapshot = next(item for item in snapshots if item["snapshot_id"] == "snap_0000001")
    entity = next(item for item in snapshot["entities"] if item["subject"]["entity_id"] == "t_ngt")
    entity["metrics"]["xg"] = 0.3099
    result = candidates_for(fixture_docs, snapshots=snapshots)
    card = next(item for item in result.candidates if item.kind == "stat_card")

    assert card.payload["metrics"][0]["value"] == 0.31
    assert card.payload["metrics"][0]["unit"] == "xg"


def test_stat_card_never_cites_a_snapshot_newer_than_the_claim(fixture_docs):
    snapshots = copy.deepcopy(fixture_docs["snapshots"])
    future = copy.deepcopy(
        next(item for item in snapshots if item["snapshot_id"] == "snap_0000001")
    )
    future["snapshot_id"] = "snap_0000009"
    future["as_of_seq"] = 16
    future["window"] = {"from_ms": 0, "to_ms": 2_820_000}
    snapshots.insert(0, future)
    result = candidates_for(fixture_docs, snapshots=snapshots)
    card = next(item for item in result.candidates if item.kind == "stat_card")

    assert card.source["snapshot_id"] == "snap_0000001"


def test_momentum_bar_reads_any_team_index_metric(fixture_docs):
    snapshots = copy.deepcopy(fixture_docs["snapshots"])
    snapshot = next(item for item in snapshots if item["snapshot_id"] == "snap_0000003")
    for entity in snapshot["entities"]:
        entity["metrics"]["pressure_index"] = entity["metrics"].pop("control_index")
    result = candidates_for(fixture_docs, snapshots=snapshots)
    bars = [item for item in result.candidates if item.kind == "momentum_bar"]

    assert len(bars) == 1
    assert bars[0].payload["metric"] == "pressure_index"
    assert bars[0].payload["window"] == snapshot["window"]


def test_threshold_notice_documents_are_consumed(fixture_docs):
    result = candidates_for(
        fixture_docs,
        config=OverlayConfig(derive_threshold_notices=False),
        threshold_notices=[{"type": "threshold", "snapshot_id": "snap_0000002"}],
    )
    tags = [
        item
        for item in result.candidates
        if item.kind == "player_tag" and item.payload["indicator"]
    ]

    assert len(tags) == 1
    assert tags[0].payload == {
        "player_id": "p_205",
        "indicator": {"metric": "speed_kmh", "threshold": 10.0, "observed": 12.4},
    }


def _speed_notice(fixture_docs):
    """The exact threshold notice the stats runner publishes for a speed fire."""
    snapshot = next(
        item for item in fixture_docs["snapshots"] if item["snapshot_id"] == "snap_0000002"
    )
    entity = snapshot["entities"][0]
    return {
        "type": "threshold",
        "match_id": snapshot["match_id"],
        "seq": snapshot["as_of_seq"],
        "match_time_ms": snapshot["window"]["to_ms"],
        "player_id": entity["subject"]["entity_id"],
        "metric": "speed_kmh",
        "snapshot_metric": "top_speed_kmh",
        "threshold": 10.0,
        "observed": entity["metrics"]["top_speed_kmh"],
        "snapshot_id": snapshot["snapshot_id"],
    }


def test_speed_notice_reads_the_snapshot_metric_not_the_indicator(fixture_docs):
    """C2: `metric` is speed_kmh but the snapshot holds top_speed_kmh."""
    notice = _speed_notice(fixture_docs)
    result = candidates_for(
        fixture_docs,
        config=OverlayConfig(derive_threshold_notices=False),
        threshold_notices=[notice],
    )
    tags = [
        item
        for item in result.candidates
        if item.kind == "player_tag" and item.payload["indicator"]
    ]

    assert len(tags) == 1
    assert tags[0].payload["indicator"] == {
        "metric": "speed_kmh",
        "threshold": 10.0,
        "observed": notice["observed"],
    }


def test_speed_notice_without_snapshot_metric_falls_back_to_the_indicator(fixture_docs):
    notice = _speed_notice(fixture_docs)
    notice.pop("snapshot_metric")
    result = candidates_for(
        fixture_docs,
        config=OverlayConfig(derive_threshold_notices=False),
        threshold_notices=[notice],
    )
    tags = [
        item
        for item in result.candidates
        if item.kind == "player_tag" and item.payload["indicator"]
    ]

    assert len(tags) == 1
    assert tags[0].payload["indicator"]["metric"] == "speed_kmh"


def test_notice_with_an_unknown_indicator_falls_back_to_the_snapshot(fixture_docs):
    result = candidates_for(
        fixture_docs,
        config=OverlayConfig(derive_threshold_notices=False),
        threshold_notices=[
            {
                "type": "threshold",
                "snapshot_id": "snap_0000002",
                "metric": "not_a_registered_indicator",
            }
        ],
    )
    tags = [
        item
        for item in result.candidates
        if item.kind == "player_tag" and item.payload["indicator"]
    ]

    assert len(tags) == 1
    assert tags[0].payload["indicator"]["metric"] == "speed_kmh"


def test_malformed_threshold_notice_fails_loudly(fixture_docs):
    with pytest.raises(ValueError):
        candidates_for(
            fixture_docs,
            config=OverlayConfig(derive_threshold_notices=False),
            threshold_notices=[{"type": "threshold"}],
        )


def test_every_player_tag_indicator_meets_its_threshold(fixture_docs):
    result = compile_fixture(fixture_docs)
    indicators = [
        overlay["payload"]["indicator"]
        for overlay in result.overlays
        if overlay["kind"] == "player_tag" and overlay["payload"]["indicator"]
    ]

    assert indicators
    assert all(item["observed"] >= item["threshold"] for item in indicators)


def test_cited_snapshots_are_never_newer_than_the_trigger(fixture_docs):
    snapshots = {item["snapshot_id"]: item for item in fixture_docs["snapshots"]}
    for overlay in compile_fixture(fixture_docs).overlays:
        snapshot_id = overlay["source"].get("snapshot_id")
        if snapshot_id:
            assert snapshots[snapshot_id]["as_of_seq"] <= overlay["timing"]["trigger_seq"]


def test_compiler_regenerates_the_example_overlays_semantically(fixture_docs):
    compiled = compile_fixture(fixture_docs, profiles=[fixture_docs["profiles"][0]]).overlays
    for expected in fixture_docs["overlays"]:
        matches = [
            overlay
            for overlay in compiled
            if overlay["kind"] == expected["kind"] and overlay["source"] == expected["source"]
        ]
        assert matches, f"{expected['overlay_id']} was not regenerated"
        if expected["kind"] == "lower_third":
            assert any(
                overlay["payload"]["text"] == expected["payload"]["text"] for overlay in matches
            )


def test_invalid_input_documents_fail_loudly(fixture_docs):
    events = copy.deepcopy(fixture_docs["events"])
    del events[0]["type"]
    with pytest.raises(ValueError, match="invalid overlay inputs"):
        compile_fixture(fixture_docs, events=events)


def test_speed_notice_trigger_is_never_before_the_cited_snapshot(fixture_docs):
    snapshots = copy.deepcopy(fixture_docs["snapshots"])
    snapshot = next(item for item in snapshots if item["snapshot_id"] == "snap_0000002")
    snapshot["as_of_seq"] = 11
    snapshot["window"] = {"from_ms": 0, "to_ms": fixture_docs["events"][10]["match_time_ms"]}
    result = compile_fixture(
        fixture_docs, snapshots=snapshots, profiles=[fixture_docs["profiles"][0]]
    )
    by_id = {item["snapshot_id"]: item for item in snapshots}

    for overlay in result.overlays:
        snapshot_id = overlay["source"].get("snapshot_id")
        if snapshot_id:
            assert by_id[snapshot_id]["as_of_seq"] <= overlay["timing"]["trigger_seq"]
    assert not [
        overlay
        for overlay in result.overlays
        if overlay["kind"] == "player_tag"
        and overlay["payload"]["player_id"] == "p_205"
        and overlay["payload"]["indicator"]
    ]
