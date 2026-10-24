"""Stats-engine contract version gate (requirement 1.5)."""

from __future__ import annotations

import stats_ref

# The STATS.md / stats_ref.py version this engine was written against. A formula or
# constant change in the frozen contracts bumps STATS_ENGINE_VERSION, and this service
# must then be reviewed and updated rather than silently emitting different numbers.
EXPECTED_STATS_ENGINE_VERSION = "0.1.0"


class ContractVersionError(RuntimeError):
    """The installed stats definitions are not the ones this engine implements."""


def check_stats_engine_version(
    installed: str, expected: str = EXPECTED_STATS_ENGINE_VERSION
) -> str:
    """Return the installed version or refuse to start."""
    if installed != expected:
        raise ContractVersionError(
            f"stats engine expected contracts version {expected!r} but the installed "
            f"contracts provide {installed!r}; refusing to start"
        )
    if installed != stats_ref.STATS_ENGINE_VERSION:
        raise ContractVersionError(
            f"installed stats_ref reports {stats_ref.STATS_ENGINE_VERSION!r}, "
            f"not the expected {installed!r}; refusing to start"
        )
    return installed
