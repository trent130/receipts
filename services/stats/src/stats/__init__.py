"""Deterministic stats engine (Interpret, deterministic half)."""

from .cache import SnapshotCache, snapshot_key
from .runner import StatsRunner, StatsRunnerError, run_local
from .service import StatsDocumentError, StatsRequestError, StatsService
from .standing import (
    REFRESH_INTERVAL_MS,
    ROLLING_WINDOW_MS,
    STANDING_TEAM_METRICS,
    StandingError,
    StandingScheduler,
    ThresholdConfig,
    ThresholdDetector,
    ThresholdFire,
)
from .state import MATCH_STATE_MATCH_METRICS, MATCH_STATE_TEAM_METRICS, MatchStateBuilder
from .stream import StreamValidationError, load_events, validate_stream
from .version import EXPECTED_STATS_ENGINE_VERSION, ContractVersionError

__all__ = [
    "ContractVersionError",
    "EXPECTED_STATS_ENGINE_VERSION",
    "MATCH_STATE_MATCH_METRICS",
    "MATCH_STATE_TEAM_METRICS",
    "REFRESH_INTERVAL_MS",
    "ROLLING_WINDOW_MS",
    "STANDING_TEAM_METRICS",
    "SnapshotCache",
    "StandingError",
    "StandingScheduler",
    "MatchStateBuilder",
    "StatsDocumentError",
    "StatsRequestError",
    "StatsRunner",
    "StatsRunnerError",
    "StatsService",
    "StreamValidationError",
    "ThresholdConfig",
    "ThresholdDetector",
    "ThresholdFire",
    "load_events",
    "run_local",
    "snapshot_key",
    "validate_stream",
]
