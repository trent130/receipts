"""Task 1: the library over the contract fixture stream (requirements 1.2, 1.3, 1.5, 4.1)."""

from __future__ import annotations

import copy
import json
from typing import Any

import pytest
import stats_ref
import validate as contracts
from stats.service import StatsRequestError, StatsService
from stats.version import ContractVersionError, check_stats_engine_version
from support import MATCH_ID, VALID, load_json, load_jsonl, match, player, team

TEAM_METRICS = ["goals", "shots", "xg", "possession_pct", "control_index", "pressures"]


def fixture_requests() -> list[tuple[int, int, list[dict[str, Any]]]]:
    """The exact requests that regenerate contracts/examples/valid/snapshots.json."""
    return [
        (15, 20500, [
            {"subject": team("t_ngt"), "metrics": TEAM_METRICS},
            {"subject": team("t_ald"), "metrics": TEAM_METRICS},
        ]),
        (10, 8000, [
            {"subject": player("p_205"), "metrics": ["pressures", "tackles_won", "top_speed_kmh"]},
        ]),
        (15, 20500, [
            {"subject": team("t_ngt"), "metrics": ["control_index"]},
            {"subject": team("t_ald"), "metrics": ["control_index"]},
        ]),
        (16, 2820000, [
            {"subject": team("t_ngt"), "metrics": [*TEAM_METRICS, "ppda"]},
            {"subject": team("t_ald"), "metrics": [*TEAM_METRICS, "ppda"]},
            {"subject": match(), "metrics": ["max_ball_speed_kmh"]},
        ]),
    ]


def regenerate(events: list[dict]) -> list[dict]:
    service = StatsService(events)
    return [
        service.snapshot(MATCH_ID, as_of, {"from_ms": 0, "to_ms": to_ms}, requests)
        for as_of, to_ms, requests in fixture_requests()
    ]


def test_regenerates_the_example_snapshots_byte_for_byte(fixture_events, fixture_snapshots):
    docs = regenerate(fixture_events)
    expected = (VALID / "snapshots.json").read_text(encoding="utf-8")
    assert json.dumps(docs, indent=2) + "\n" == expected
    assert docs == fixture_snapshots


def test_every_snapshot_passes_validate_snapshot_and_check_snapshots(fixture_events):
    docs = regenerate(fixture_events)
    for doc in docs:
        assert contracts.validate_snapshot(doc) == []
    assert contracts.check_snapshots(docs, fixture_events) == []


def test_snapshot_values_equal_stats_ref_directly(fixture_events):
    service = StatsService(fixture_events)
    team_metrics = [
        metric for metric, scope in contracts.METRIC_SCOPE.items() if "team" in scope
    ]
    doc = service.snapshot(
        MATCH_ID,
        15,
        {"from_ms": 0, "to_ms": 20500},
        [{"subject": team("t_ngt"), "metrics": team_metrics}],
    )
    ctx = stats_ref.StatsContext(fixture_events, 15)
    window = {"from_ms": 0, "to_ms": 20500}
    got = {metric: value for metric, value in doc["entities"][0]["metrics"].items()}
    expected = {
        metric: ctx.metric(team("t_ngt"), metric, window)
        for metric in doc["entities"][0]["metrics"]
    }
    assert got == {k: v for k, v in expected.items() if v is not None}


def test_every_snapshot_records_the_stats_ref_version(fixture_events):
    for doc in regenerate(fixture_events):
        assert doc["stats_engine_version"] == stats_ref.STATS_ENGINE_VERSION


def test_undefined_metrics_are_omitted_and_empty_entities_dropped(fixture_events):
    service = StatsService(fixture_events)
    doc = service.snapshot(
        MATCH_ID,
        8,
        {"from_ms": 0, "to_ms": 6100},
        [
            {"subject": player("p_101"), "metrics": ["pass_accuracy_pct"]},
            {"subject": player("p_205"), "metrics": ["pressures", "pass_accuracy_pct"]},
        ],
    )
    # p_101 made no pass, so accuracy is undefined and the empty entity is dropped.
    assert [entity["subject"]["entity_id"] for entity in doc["entities"]] == ["p_205"]
    assert doc["entities"][0]["metrics"] == {"pressures": 1.0}
    assert contracts.validate_snapshot(doc) == []


def test_a_snapshot_with_no_defined_metric_is_rejected(fixture_events):
    service = StatsService(fixture_events)
    with pytest.raises(StatsRequestError, match="defined"):
        service.snapshot(
            MATCH_ID,
            8,
            {"from_ms": 0, "to_ms": 6100},
            [{"subject": player("p_101"), "metrics": ["pass_accuracy_pct", "avg_pass_length_m"]}],
        )


@pytest.mark.parametrize(
    ("subject", "metric"),
    [
        (player("p_205"), "possession_pct"),
        (player("p_205"), "control_index"),
        (team("t_ngt"), "max_ball_speed_kmh"),
        (match(), "goals"),
        (match(), "ppda"),
    ],
)
def test_metric_outside_the_subject_scope_is_rejected(fixture_events, subject, metric):
    service = StatsService(fixture_events)
    with pytest.raises(StatsRequestError, match=metric):
        service.snapshot(
            MATCH_ID,
            16,
            {"from_ms": 0, "to_ms": 2820000},
            [{"subject": subject, "metrics": [metric]}],
        )


def test_unknown_metric_is_rejected(fixture_events):
    service = StatsService(fixture_events)
    with pytest.raises(StatsRequestError, match="unknown metric"):
        service.snapshot(
            MATCH_ID,
            15,
            {"from_ms": 0, "to_ms": 20500},
            [{"subject": team("t_ngt"), "metrics": ["goals_per_90"]}],
        )


def test_unknown_subject_is_rejected(fixture_events):
    service = StatsService(fixture_events)
    for subject in (player("p_999"), team("t_nope"), match("other-match")):
        with pytest.raises(StatsRequestError, match="unknown"):
            service.snapshot(
                MATCH_ID,
                15,
                {"from_ms": 0, "to_ms": 20500},
                [{"subject": subject, "metrics": ["goals"]}],
            )


def test_duplicate_subject_is_rejected(fixture_events):
    service = StatsService(fixture_events)
    with pytest.raises(StatsRequestError, match="duplicate"):
        service.snapshot(
            MATCH_ID,
            15,
            {"from_ms": 0, "to_ms": 20500},
            [
                {"subject": team("t_ngt"), "metrics": ["goals"]},
                {"subject": team("t_ngt"), "metrics": ["shots"]},
            ],
        )


def test_window_must_end_at_or_before_the_as_of_event(fixture_events):
    service = StatsService(fixture_events)
    with pytest.raises(StatsRequestError, match="after the as-of"):
        service.snapshot(
            MATCH_ID,
            8,
            {"from_ms": 0, "to_ms": 8001},
            [{"subject": team("t_ngt"), "metrics": ["goals"]}],
        )


@pytest.mark.parametrize(
    "window",
    [
        {"from_ms": 20500, "to_ms": 20500},
        {"from_ms": 21000, "to_ms": 20500},
        {"from_ms": -1, "to_ms": 20500},
        {"from_ms": 0.5, "to_ms": 20500},
        {"from_ms": 0, "to_ms": 20500.0},
        {"from_ms": 0},
    ],
)
def test_invalid_windows_are_rejected(fixture_events, window):
    service = StatsService(fixture_events)
    with pytest.raises(StatsRequestError, match="window"):
        service.snapshot(
            MATCH_ID,
            15,
            window,
            [{"subject": team("t_ngt"), "metrics": ["goals"]}],
        )


@pytest.mark.parametrize("as_of_seq", [0, -1, 17, 10_000_000])
def test_as_of_seq_outside_the_stream_is_rejected(fixture_events, as_of_seq):
    service = StatsService(fixture_events)
    with pytest.raises(StatsRequestError, match="as_of_seq"):
        service.snapshot(
            MATCH_ID,
            as_of_seq,
            {"from_ms": 0, "to_ms": 20500},
            [{"subject": team("t_ngt"), "metrics": ["goals"]}],
        )


def test_match_id_must_match_the_loaded_stream(fixture_events):
    service = StatsService(fixture_events)
    with pytest.raises(StatsRequestError, match="match_id"):
        service.snapshot(
            "some-other-match",
            15,
            {"from_ms": 0, "to_ms": 20500},
            [{"subject": team("t_ngt"), "metrics": ["goals"]}],
        )


def test_invalid_event_documents_are_rejected_loudly(fixture_events):
    bad = copy.deepcopy(fixture_events)
    bad[3]["payload"]["outcome"] = "teleported"
    with pytest.raises(ValueError, match="event"):
        StatsService(bad)

    bad_stream = copy.deepcopy(fixture_events)
    bad_stream[3]["seq"] = 99
    with pytest.raises(ValueError, match="seq"):
        StatsService(bad_stream)


def test_recompute_returns_the_value_and_engine_version(fixture_events):
    service = StatsService(fixture_events)
    result = service.recompute(
        team("t_ngt"), "xg", {"from_ms": 0, "to_ms": 20500}, 15
    )
    assert result == {"value": 0.31, "stats_engine_version": stats_ref.STATS_ENGINE_VERSION}


def test_recompute_is_scoped_to_as_of_seq_without_stale_cache(fixture_events):
    service = StatsService(fixture_events)
    early = service.recompute(team("t_ngt"), "xg", {"from_ms": 0, "to_ms": 8000}, 9)
    late = service.recompute(team("t_ngt"), "xg", {"from_ms": 0, "to_ms": 20500}, 15)
    early_again = service.recompute(team("t_ngt"), "xg", {"from_ms": 0, "to_ms": 8000}, 9)
    assert early["value"] == 0.0
    assert late["value"] == 0.31
    assert early_again == early


def test_recompute_reports_undefined_as_none(fixture_events):
    service = StatsService(fixture_events)
    result = service.recompute(
        player("p_101"), "pass_accuracy_pct", {"from_ms": 0, "to_ms": 2820000}, 16
    )
    assert result["value"] is None
    assert result["stats_engine_version"] == stats_ref.STATS_ENGINE_VERSION


def test_recompute_rejects_a_window_after_the_as_of_event(fixture_events):
    service = StatsService(fixture_events)
    with pytest.raises(StatsRequestError, match="after the as-of"):
        service.recompute(team("t_ngt"), "xg", {"from_ms": 0, "to_ms": 20500}, 9)


def test_recompute_rejects_a_metric_outside_the_subject_scope(fixture_events):
    service = StatsService(fixture_events)
    with pytest.raises(StatsRequestError, match="ppda"):
        service.recompute(player("p_205"), "ppda", {"from_ms": 0, "to_ms": 20500}, 15)


def test_service_refuses_to_start_on_a_contract_version_mismatch(fixture_events):
    with pytest.raises(ContractVersionError, match="9.9.9"):
        StatsService(fixture_events, expected_stats_engine_version="9.9.9")
    service = StatsService(fixture_events)
    assert service.stats_engine_version == stats_ref.STATS_ENGINE_VERSION


def test_version_check_helper():
    assert (
        check_stats_engine_version(stats_ref.STATS_ENGINE_VERSION, stats_ref.STATS_ENGINE_VERSION)
        == stats_ref.STATS_ENGINE_VERSION
    )
    with pytest.raises(ContractVersionError):
        check_stats_engine_version("0.0.1", stats_ref.STATS_ENGINE_VERSION)


def test_snapshot_requests_may_be_passed_as_the_contract_examples(fixture_events):
    # Guard against tests drifting from the fixture generator's request shape.
    raw = load_json(VALID / "snapshots.json")
    service = StatsService(fixture_events)
    requests = [
        {
            "subject": entity["subject"],
            "metrics": list(entity["metrics"]),
        }
        for entity in raw[0]["entities"]
    ]
    doc = service.snapshot(MATCH_ID, 15, raw[0]["window"], requests)
    assert doc["entities"] == raw[0]["entities"]


def test_load_jsonl_is_stable(fixture_events):
    # The fixture loader used by the tests must not silently skip blank lines.
    raw = (VALID / "match_stream.jsonl").read_text(encoding="utf-8")
    assert load_jsonl(VALID / "match_stream.jsonl") == fixture_events
    assert len(raw.splitlines()) == len(fixture_events)
