from __future__ import annotations

import copy

from overlay.priority import boost_for_claim, priority_for_claim, priority_for_source


def test_claim_priority_uses_selected_salience_boost_and_cap(fixture_docs):
    profile = fixture_docs["profiles"][0]
    claim = fixture_docs["claims"][0]
    claims = {item["claim_id"]: item for item in fixture_docs["claims"]}
    events = {item["event_id"]: item for item in fixture_docs["events"]}

    assert boost_for_claim(claim, profile, claims, events) == 0
    assert priority_for_claim(claim, profile, claims, events) == 82

    boosted = copy.deepcopy(profile)
    boosted["favorite_team_ids"] = ["t_ngt"]
    boosted["focus"] = {"kind": "metric", "metric": "xg"}
    assert boost_for_claim(claim, boosted, claims, events) == 25
    assert priority_for_claim(claim, boosted, claims, events) == 100


def test_causal_claim_gets_boost_from_verified_dependency_subject(fixture_docs):
    profile = fixture_docs["profiles"][0]
    claim = fixture_docs["claims"][4]
    claims = {item["claim_id"]: item for item in fixture_docs["claims"]}
    events = {item["event_id"]: item for item in fixture_docs["events"]}

    assert boost_for_claim(claim, profile, claims, events) == 15
    assert priority_for_claim(claim, profile, claims, events) == 85


def test_source_priority_uses_per_kind_base_and_focus_metric(fixture_docs):
    profile = fixture_docs["profiles"][0]
    assert priority_for_source("momentum_bar", profile, metric="control_index") == 35
    profile["focus"] = {"kind": "metric", "metric": "control_index"}
    assert priority_for_source("momentum_bar", profile, metric="control_index") == 45


def test_favorite_and_focus_do_not_stack_for_the_same_player(fixture_docs):
    profile = fixture_docs["profiles"][1]
    claim = fixture_docs["claims"][1]
    claims = {item["claim_id"]: item for item in fixture_docs["claims"]}
    events = {item["event_id"]: item for item in fixture_docs["events"]}

    assert claim["assertion"]["subject"]["entity_id"] == "p_205"
    profile["focus"] = {"kind": "player", "player_id": "p_205"}
    profile["favorite_player_ids"] = ["p_205"]
    assert boost_for_claim(claim, profile, claims, events) == 15
