from __future__ import annotations

import copy
import random

import pytest
import validate
from overlay.compile import FixedClock, compile_overlays, count_shown_ineligible
from overlay.config import OverlayConfig
from overlay.triggers import build_candidates


def test_fixture_compile_is_deterministic_and_valid(fixture_docs):
    clock = FixedClock("2026-10-14T10:00:00.000Z")
    first = compile_overlays(
        events=fixture_docs["events"],
        claims=fixture_docs["claims"],
        verdicts=fixture_docs["verdicts"],
        snapshots=fixture_docs["snapshots"],
        profiles=fixture_docs["profiles"],
        clock=clock,
        require_reviewed=False,
    )
    second = compile_overlays(
        events=fixture_docs["events"],
        claims=fixture_docs["claims"],
        verdicts=fixture_docs["verdicts"],
        snapshots=fixture_docs["snapshots"],
        profiles=fixture_docs["profiles"],
        clock=clock,
        require_reviewed=False,
    )

    def no_wall_clock(items):
        return [{key: value for key, value in item.items() if key != "latency"} for item in items]

    assert no_wall_clock(first.overlays) == no_wall_clock(second.overlays)
    assert all(validate.validate_overlay(item) == [] for item in first.overlays)
    assert (
        validate.check_overlays(
            first.overlays,
            fixture_docs["claims"],
            fixture_docs["events"],
            fixture_docs["verdicts"],
            snapshots=fixture_docs["snapshots"],
            profiles=fixture_docs["profiles"],
        )
        == []
    )
    assert first.metrics.unverified_shown == 0


def test_compile_report_contains_all_four_kinds(fixture_docs):
    result = compile_overlays(
        events=fixture_docs["events"],
        claims=fixture_docs["claims"],
        verdicts=fixture_docs["verdicts"],
        snapshots=fixture_docs["snapshots"],
        profiles=fixture_docs["profiles"],
        clock=FixedClock("2026-10-14T10:00:00.000Z"),
    )
    assert {item["kind"] for item in result.overlays} == {
        "lower_third",
        "stat_card",
        "momentum_bar",
        "player_tag",
    }
    assert result.metrics.density_omitted > 0


def test_unverified_claim_only_appears_as_dropped(fixture_docs):
    result = compile_overlays(
        events=fixture_docs["events"],
        claims=fixture_docs["claims"],
        verdicts=fixture_docs["verdicts"],
        snapshots=fixture_docs["snapshots"],
        profiles=[fixture_docs["profiles"][0]],
        clock=FixedClock("2026-10-14T10:00:00.000Z"),
    )
    rejected = next(item for item in result.overlays if "cl_0000004" in item["source"]["claim_ids"])
    assert rejected["disposition"] == "dropped"
    assert rejected["drop_reason"] == "unverified"
    assert result.metrics.unverified_shown == 0


def test_seeded_random_resolver_outputs_always_validate(fixture_docs):
    rng = random.Random(55)
    for _ in range(20):
        claims = fixture_docs["claims"]
        selected_ids = {claim["claim_id"] for claim in claims if rng.random() < 0.7}
        if not selected_ids:
            selected_ids.add(claims[0]["claim_id"])
        result = compile_overlays(
            events=fixture_docs["events"],
            claims=claims,
            verdicts=fixture_docs["verdicts"],
            snapshots=fixture_docs["snapshots"],
            profiles=[fixture_docs["profiles"][0]],
            config=OverlayConfig(
                durations_ms={
                    "lower_third": rng.choice([500, 3000, 7000]),
                    "stat_card": rng.choice([500, 4000, 8000]),
                    "momentum_bar": rng.choice([500, 5000, 10000]),
                    "player_tag": rng.choice([500, 1500, 3000]),
                }
            ),
            clock=FixedClock("2026-10-14T10:00:00.000Z"),
            claim_filter=selected_ids,
        )
        assert (
            validate.check_overlays(
                result.overlays,
                claims,
                fixture_docs["events"],
                fixture_docs["verdicts"],
                snapshots=fixture_docs["snapshots"],
                profiles=[fixture_docs["profiles"][0]],
            )
            == []
        )


def test_each_active_profile_gets_its_own_stream(compile_docs, fixture_docs):
    result = compile_docs()
    streams = result.streams_by_profile(fixture_docs["profiles"])

    assert list(streams) == ["prof_analyst_en", "prof_casual_sw"]
    assert all(streams.values())
    for profile_id, stream in streams.items():
        profile = next(
            item for item in fixture_docs["profiles"] if item["profile_id"] == profile_id
        )
        assert all(item["profile_id"] == profile_id for item in stream)
        assert all(item["lang"] == profile["lang"] for item in stream)
    assert sum(len(stream) for stream in streams.values()) == len(result.overlays)


def test_profile_boosts_appear_in_stream_priority(compile_docs):
    result = compile_docs()
    sw_card = next(
        item
        for item in result.overlays
        if item["kind"] == "stat_card" and item["profile_id"] == "prof_casual_sw"
    )

    assert sw_card["priority"] == 97  # 82 salience + 15 favorite team


def test_density_floor_omits_and_counts_without_dropped_records(compile_docs, fixture_docs):
    result = compile_docs()
    profiles = {item["profile_id"]: item for item in fixture_docs["profiles"]}
    floors = {"minimal": 70, "standard": 40, "rich": 0}
    for overlay in result.overlays:
        profile = profiles[overlay["profile_id"]]
        assert overlay["priority"] >= floors[profile["density"]]

    built = build_candidates(
        events=fixture_docs["events"],
        claims=fixture_docs["claims"],
        verdicts=fixture_docs["verdicts"],
        snapshots=fixture_docs["snapshots"],
        profiles=fixture_docs["profiles"],
        config=OverlayConfig(),
    )
    omitted = {
        candidate.overlay_id
        for candidate in built.candidates
        if candidate.priority < floors[profiles[candidate.profile_id]["density"]]
    }
    streamed = {overlay["overlay_id"] for overlay in result.overlays}

    assert omitted
    assert result.metrics.density_omitted == len(omitted)
    assert not (omitted & streamed)
    assert all("density" not in overlay.get("drop_reason", "") for overlay in result.overlays)


def test_density_floor_is_inclusive(compile_docs, fixture_docs):
    profiles = copy.deepcopy(fixture_docs["profiles"])
    profiles[1]["density"] = "standard"
    result = compile_docs(profiles=profiles)
    tags = [
        item
        for item in result.overlays
        if item["profile_id"] == profiles[1]["profile_id"] and item["kind"] == "player_tag"
    ]

    assert any(item["priority"] == 40 for item in tags)


def test_stale_decisions_are_written_with_a_valid_reason(compile_docs):
    result = compile_docs(config=OverlayConfig(compile_delay_ms=9000))

    assert result.overlays
    assert all(item["disposition"] == "dropped" for item in result.overlays)
    reasons = {item["drop_reason"] for item in result.overlays}
    assert "stale" in reasons
    assert reasons <= {"stale", "unverified"}


def test_collision_and_preemption_decisions_are_written(compile_docs, fixture_docs):
    snapshots = copy.deepcopy(fixture_docs["snapshots"])
    notices = [{"type": "threshold", "snapshot_id": "snap_0000002"}]
    for index, player_id in enumerate(("p_207", "p_209"), start=10):
        snapshot_id = f"snap_00000{index}"
        snapshots.append(
            {
                "schema_version": "1.0.0",
                "snapshot_id": snapshot_id,
                "match_id": fixture_docs["events"][0]["match_id"],
                "as_of_seq": 10,
                "stats_engine_version": "0.1.0",
                "window": {"from_ms": 0, "to_ms": 8000},
                "entities": [
                    {
                        "subject": {"entity_type": "player", "entity_id": player_id},
                        "metrics": {"distance_km": 0.5},
                    }
                ],
            }
        )
        notices.append({"type": "threshold", "snapshot_id": snapshot_id})
    profiles = copy.deepcopy(fixture_docs["profiles"])
    profiles[0]["focus"] = {"kind": "player", "player_id": "p_110"}
    result = compile_docs(
        snapshots=snapshots,
        profiles=profiles,
        threshold_notices=notices,
    )

    preempted = [item for item in result.overlays if item["disposition"] == "preempted"]
    assert preempted
    assert all(item["displaced_by"] for item in preempted)


def test_compile_rejects_a_queue_limit_the_contract_cannot_represent(compile_docs):
    with pytest.raises(ValueError, match="contract cannot represent"):
        compile_docs(
            config=OverlayConfig(
                queue_limits_ms={
                    "lower_third": 1,
                    "stat_card": 1,
                    "momentum_bar": 1,
                    "player_tag": 1,
                }
            )
        )


def test_trigger_seq_and_start_respect_the_compile_delay(compile_docs, fixture_docs):
    delay = 250
    result = compile_docs(config=OverlayConfig(compile_delay_ms=delay))

    for item in result.overlays:
        trigger = fixture_docs["events"][item["timing"]["trigger_seq"] - 1]
        actual = item["timing"]["start_ms"] - trigger["match_time_ms"]
        assert actual >= delay
        if item["disposition"] in {"scheduled", "preempted"}:
            assert actual <= validate.MAX_QUEUE_DELAY_MS[item["kind"]]


def test_lower_third_trigger_is_the_claim_as_of_seq(compile_docs, fixture_docs):
    claims = {item["claim_id"]: item for item in fixture_docs["claims"]}
    for overlay in compile_docs().overlays:
        if overlay["kind"] == "lower_third":
            claim = claims[overlay["source"]["claim_ids"][0]]
            assert overlay["timing"]["trigger_seq"] == claim["as_of_seq"]


def test_durations_default_per_kind_and_come_from_config(compile_docs):
    defaults = {
        "lower_third": 7_000,
        "stat_card": 8_000,
        "momentum_bar": 10_000,
        "player_tag": 3_000,
    }
    for overlay in compile_docs().overlays:
        assert overlay["timing"]["duration_ms"] == defaults[overlay["kind"]]

    custom = {"lower_third": 1_500, "stat_card": 2_500, "momentum_bar": 3_500, "player_tag": 500}
    for overlay in compile_docs(config=OverlayConfig(durations_ms=custom)).overlays:
        assert overlay["timing"]["duration_ms"] == custom[overlay["kind"]]


def test_count_shown_ineligible_detects_unverified_and_superseded():
    claims = [{"claim_id": "cl_a"}, {"claim_id": "cl_b", "supersedes": "cl_a"}]
    verdicts = [{"claim_id": "cl_a", "attempt": 1, "verdict_id": "vd_1", "status": "verified"}]
    overlay = {"disposition": "scheduled", "source": {"claim_ids": ["cl_a"]}}

    assert count_shown_ineligible([overlay], claims, verdicts) == 1
    assert count_shown_ineligible([{**overlay, "disposition": "dropped"}], claims, verdicts) == 0


def test_rejected_claim_never_appears_as_shown(compile_docs):
    result = compile_docs()
    shown = [item for item in result.overlays if item["disposition"] in {"scheduled", "preempted"}]

    assert not [item for item in shown if "cl_0000004" in item["source"]["claim_ids"]]
    assert result.metrics.unverified_shown == 0


def test_verified_but_superseded_claim_is_never_emitted(compile_docs, fixture_docs):
    claims = copy.deepcopy(fixture_docs["claims"])
    verdicts = copy.deepcopy(fixture_docs["verdicts"])
    rewrite = copy.deepcopy(next(item for item in claims if item["claim_id"] == "cl_0000005"))
    rewrite["claim_id"] = "cl_0000006"
    rewrite["supersedes"] = "cl_0000005"
    claims.append(rewrite)
    verdict = copy.deepcopy(next(item for item in verdicts if item["claim_id"] == "cl_0000005"))
    verdict["verdict_id"] = "vd_0000006"
    verdict["claim_id"] = "cl_0000006"
    verdict["attempt"] = 1
    verdicts.append(verdict)

    result = compile_docs(claims=claims, verdicts=verdicts)

    assert not [item for item in result.overlays if "cl_0000005" in item["source"]["claim_ids"]]
    assert [item for item in result.overlays if "cl_0000006" in item["source"]["claim_ids"]]


def test_unverified_metric_claim_only_appears_as_dropped(compile_docs, fixture_docs):
    verdicts = [item for item in fixture_docs["verdicts"] if item["claim_id"] != "cl_0000001"]
    result = compile_docs(verdicts=verdicts)
    cards = [item for item in result.overlays if item["kind"] == "stat_card"]

    assert cards
    assert all(item["disposition"] == "dropped" for item in cards)
    assert all(item["drop_reason"] == "unverified" for item in cards)
    assert result.metrics.unverified_shown == 0


def test_latency_is_stamped_from_the_trigger_event(compile_docs, fixture_docs):
    stages = {"interpret": 1, "explain": 2, "verify": 3, "render": 4}
    result = compile_docs()
    for overlay in result.overlays:
        trigger = fixture_docs["events"][overlay["timing"]["trigger_seq"] - 1]
        assert overlay["latency"]["event_emitted_at"] == trigger["emitted_at"]
        assert overlay["latency"]["compiled_at"] == "2026-10-14T11:00:00.000Z"
        assert overlay["latency"]["stages_ms"] == stages


def test_missing_emitted_at_omits_latency_instead_of_fabricating_it(
    compile_docs, fixture_docs
):
    """C3: emitted_at is optional in the event contract; no latency is invented."""
    events = copy.deepcopy(fixture_docs["events"])
    for event in events:
        event.pop("emitted_at", None)

    result = compile_docs(events=events)

    assert result.overlays
    assert all("latency" not in overlay for overlay in result.overlays)
    assert all(validate.validate_overlay(overlay) == [] for overlay in result.overlays)
    assert result.metrics.latency == {}


def test_generated_file_to_overlay_tolerates_missing_emitted_at(tmp_path, fixture_docs):
    """C3: a file from `generator generate` has no emitted_at; compiling it must work."""
    import json

    from generator.simulation import generate_match

    events = generate_match(seed=7, minutes=2, tracking_hz=1)
    path = tmp_path / "generated.jsonl"
    path.write_text(
        "".join(json.dumps(event, sort_keys=True) + "\n" for event in events),
        encoding="utf-8",
    )
    loaded = validate.load_jsonl(path)
    assert all("emitted_at" not in event for event in loaded)

    event = next(item for item in loaded if item["type"] == "pass")
    claim = {
        "schema_version": "1.0.0",
        "claim_id": "cl_0000901",
        "match_id": event["match_id"],
        "as_of_seq": event["seq"],
        "produced_by": {
            "agent": "analyst",
            "run_id": "run_generated01",
            "agent_version": "0.1.0",
        },
        "assertion": {
            "kind": "event_occurred",
            "event_type": "pass",
            "subject": {"entity_type": "player", "entity_id": event["player_id"]},
            "window": {
                "from_ms": max(0, event["match_time_ms"] - 1),
                "to_ms": event["match_time_ms"],
            },
            "attributes": {"outcome": event["payload"]["outcome"]},
        },
        "evidence": [{"kind": "event", "event_id": event["event_id"], "role": "primary"}],
        "depends_on": [],
        "renderings": [
            {
                "lang": "en",
                "text": "A shot was taken.",
                "origin": "authored",
                "human_reviewed": False,
            }
        ],
        "salience": 0.5,
    }
    assert validate.validate_claim(claim) == []

    result = compile_overlays(
        events=loaded,
        claims=[claim],
        verdicts=[],
        snapshots=[],
        profiles=[fixture_docs["profiles"][0]],
        clock=FixedClock("2026-10-14T11:00:00.000Z"),
        stage_timings={"interpret": 1, "explain": 2, "verify": 3, "render": 4},
    )

    overlay = next(
        item for item in result.overlays if claim["claim_id"] in item["source"]["claim_ids"]
    )
    assert "latency" not in overlay
    assert validate.validate_overlay(overlay) == []
    assert result.metrics.latency == {}


def test_latency_aggregates_per_kind_and_tier(compile_docs):
    result = compile_docs()
    report = result.metrics.latency

    assert report
    for kind, tiers in report.items():
        assert sum(values["count"] for values in tiers.values()) == len(
            [overlay for overlay in result.overlays if overlay["kind"] == kind]
        )
        for values in tiers.values():
            assert set(values) == {"p50", "p95", "max", "count"}
            assert 0 <= values["p50"] <= values["p95"] <= values["max"]


def test_latency_stages_are_measured_when_not_injected(monkeypatch, fixture_docs):
    from contextlib import nullcontext

    import overlay.compile as compile_module

    monkeypatch.setattr(compile_module, "stage_span", lambda *args, **kwargs: nullcontext())
    result = compile_module.compile_overlays(
        events=fixture_docs["events"],
        claims=fixture_docs["claims"],
        verdicts=fixture_docs["verdicts"],
        snapshots=fixture_docs["snapshots"],
        profiles=fixture_docs["profiles"],
        clock=FixedClock("2026-10-14T11:00:00.000Z"),
    )

    for overlay in result.overlays:
        stages = overlay["latency"]["stages_ms"]
        assert set(stages) == {"interpret", "explain", "verify", "render"}
        assert all(isinstance(value, int) and value >= 0 for value in stages.values())


def test_now_ms_makes_late_overlays_stale(compile_docs):
    result = compile_docs(now_ms=20_500)
    late = [
        overlay
        for overlay in result.overlays
        if "cl_0000002" in overlay["source"]["claim_ids"]
    ]

    assert late
    assert all(
        overlay["disposition"] == "dropped" and overlay["drop_reason"] == "stale"
        for overlay in late
    )


def test_now_ms_never_moves_a_start_before_its_trigger(compile_docs, fixture_docs):
    for overlay in compile_docs(now_ms=0).overlays:
        trigger = fixture_docs["events"][overlay["timing"]["trigger_seq"] - 1]
        assert overlay["timing"]["start_ms"] >= trigger["match_time_ms"]


def test_negative_now_ms_fails_loudly(compile_docs):
    with pytest.raises(ValueError, match="now_ms"):
        compile_docs(now_ms=-1)


def test_event_stream_with_a_seq_gap_fails_loudly(fixture_docs):
    events = copy.deepcopy(fixture_docs["events"])
    del events[4]
    with pytest.raises(ValueError, match="invalid overlay inputs"):
        compile_overlays(
            events=events,
            claims=fixture_docs["claims"],
            verdicts=fixture_docs["verdicts"],
            snapshots=fixture_docs["snapshots"],
            profiles=fixture_docs["profiles"],
            clock=FixedClock("2026-10-14T11:00:00.000Z"),
            stage_timings={"interpret": 1, "explain": 0, "verify": 0, "render": 1},
        )
