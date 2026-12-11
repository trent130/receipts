from __future__ import annotations

import copy
import random

import validate
from overlay.compile import FixedClock, compile_overlays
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
