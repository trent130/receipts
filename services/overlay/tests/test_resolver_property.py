from __future__ import annotations

import random
from dataclasses import replace

from overlay.config import OverlayConfig
from overlay.models import OverlayCandidate
from overlay.resolver import CAPACITY, resolve


def make_candidate(rng: random.Random, index: int) -> OverlayCandidate:
    start = rng.randint(0, 60_000)
    trigger = rng.randint(0, start)
    return OverlayCandidate(
        overlay_id=f"ov_{index:07d}",
        kind=rng.choice(sorted(CAPACITY)),
        profile_id="prof_test",
        lang="en",
        match_id="match-test",
        trigger_seq=1,
        trigger_time_ms=trigger,
        start_ms=start,
        duration_ms=rng.choice([500, 1_000, 3_000, 7_000]),
        priority=rng.randint(0, 100),
        source={"claim_ids": []},
        payload={},
        eligible=rng.random() < 0.8,
        tier="fast",
        stage_timings={},
        sequence=rng.randint(0, 20),
    )


def test_resolver_invariants_on_random_candidates():
    rng = random.Random(2024)
    config = OverlayConfig()
    for _ in range(50):
        candidates = [make_candidate(rng, index) for index in range(rng.randint(0, 30))]
        decisions = resolve(candidates, config)
        by_id = {decision.candidate.overlay_id: decision for decision in decisions}

        assert len(decisions) == len(candidates)
        assert set(by_id) == {candidate.overlay_id for candidate in candidates}
        for decision in decisions:
            candidate = decision.candidate
            if not candidate.eligible:
                assert decision.disposition == "dropped"
                assert decision.drop_reason == "unverified"
            delay = candidate.start_ms - candidate.trigger_time_ms
            if decision.drop_reason == "stale":
                assert delay > config.queue_limit_for(candidate.kind)
            if decision.disposition == "dropped":
                assert decision.drop_reason in {"collision", "stale", "unverified"}
            if decision.disposition == "preempted":
                displacer = by_id[decision.displaced_by]
                assert displacer.candidate.kind == candidate.kind
                assert displacer.candidate.priority >= candidate.priority
                assert (
                    candidate.start_ms
                    < displacer.candidate.start_ms
                    < candidate.start_ms + candidate.duration_ms
                )
                assert displacer.disposition in {"scheduled", "preempted"}

        for kind, capacity in CAPACITY.items():
            marks = []
            for decision in decisions:
                candidate = decision.candidate
                if candidate.kind != kind or decision.disposition not in {
                    "scheduled",
                    "preempted",
                }:
                    continue
                end = candidate.start_ms + candidate.duration_ms
                if decision.disposition == "preempted":
                    end = min(end, by_id[decision.displaced_by].candidate.start_ms)
                marks.append((candidate.start_ms, 1))
                marks.append((end, -1))
            live = 0
            for _, delta in sorted(marks, key=lambda mark: (mark[0], mark[1])):
                live += delta
                assert live <= capacity


def test_resolver_is_deterministic_and_input_order_independent():
    rng = random.Random(7)
    candidates = [make_candidate(rng, index) for index in range(20)]
    baseline = {
        decision.candidate.overlay_id: (
            decision.disposition,
            decision.drop_reason,
            decision.displaced_by,
        )
        for decision in resolve(candidates, OverlayConfig())
    }
    for _ in range(5):
        shuffled = list(candidates)
        rng.shuffle(shuffled)
        current = {
            decision.candidate.overlay_id: (
                decision.disposition,
                decision.drop_reason,
                decision.displaced_by,
            )
            for decision in resolve(shuffled, OverlayConfig())
        }
        assert current == baseline


def test_resolver_rejects_candidates_that_start_before_their_trigger():
    rng = random.Random(3)
    candidate = replace(make_candidate(rng, 1), start_ms=0, trigger_time_ms=1)
    try:
        resolve([candidate], OverlayConfig())
    except ValueError as exc:
        assert "starts before its trigger" in str(exc)
    else:  # pragma: no cover - the resolver must fail loudly
        raise AssertionError("resolver accepted a candidate that starts before its trigger")
