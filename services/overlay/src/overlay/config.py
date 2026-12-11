"""Overlay policy configuration.

Every policy number the compiler uses lives here: durations, wait limits,
per-kind base priorities, density floors, tracking thresholds, the compile
delay budget and preemption. The defaults mirror the contract constants in
``contracts/validate.py`` so a default configuration can never disagree with
the validator.
"""

from __future__ import annotations

from dataclasses import dataclass, field

DEFAULT_DURATIONS_MS = {
    "lower_third": 7_000,
    "stat_card": 8_000,
    "momentum_bar": 10_000,
    "player_tag": 3_000,
}
DEFAULT_QUEUE_LIMITS_MS = {
    "lower_third": 8_000,
    "stat_card": 8_000,
    "momentum_bar": 3_000,
    "player_tag": 2_000,
}
DEFAULT_BASE_PRIORITIES = {
    "lower_third": 50,
    "stat_card": 50,
    "momentum_bar": 35,
    "player_tag": 40,
}
DEFAULT_DENSITY_FLOORS = {"minimal": 70, "standard": 40, "rich": 0}
DEFAULT_THRESHOLDS = {"speed_kmh": 10.0, "distance_km": 0.01}


@dataclass(frozen=True, slots=True)
class OverlayConfig:
    durations_ms: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_DURATIONS_MS))
    queue_limits_ms: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_QUEUE_LIMITS_MS))
    base_priorities: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_BASE_PRIORITIES))
    density_floors: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_DENSITY_FLOORS))
    thresholds: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_THRESHOLDS))
    compile_delay_ms: int = 100
    derive_threshold_notices: bool = True
    preemption_enabled: bool = True

    def __post_init__(self) -> None:
        for name, mapping in (
            ("durations_ms", self.durations_ms),
            ("queue_limits_ms", self.queue_limits_ms),
            ("base_priorities", self.base_priorities),
            ("density_floors", self.density_floors),
        ):
            for key, value in mapping.items():
                if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                    raise ValueError(f"{name}[{key!r}] must be a non-negative integer")
        for key, value in self.thresholds.items():
            if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
                raise ValueError(f"thresholds[{key!r}] must be a positive number")
        for key, value in self.durations_ms.items():
            if not 500 <= value <= 60_000:
                raise ValueError(
                    f"durations_ms[{key!r}] must be within the contract's 500..60000 ms"
                )
        if not isinstance(self.compile_delay_ms, int) or self.compile_delay_ms < 0:
            raise ValueError("compile_delay_ms must be a non-negative integer")

    def duration_for(self, kind: str) -> int:
        return self.durations_ms.get(kind, DEFAULT_DURATIONS_MS[kind])

    def queue_limit_for(self, kind: str) -> int:
        return self.queue_limits_ms.get(kind, DEFAULT_QUEUE_LIMITS_MS[kind])

    def base_priority_for(self, kind: str) -> int:
        return self.base_priorities.get(kind, DEFAULT_BASE_PRIORITIES.get(kind, 50))

    def density_floor_for(self, density: str) -> int:
        return self.density_floors.get(density, DEFAULT_DENSITY_FLOORS[density])

    def threshold_for(self, metric: str) -> float:
        return self.thresholds.get(metric, DEFAULT_THRESHOLDS[metric])
