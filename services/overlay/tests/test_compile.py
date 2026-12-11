from __future__ import annotations

import random

import validate
from overlay.compile import FixedClock, compile_overlays
from overlay.config import OverlayConfig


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
