"""Deterministic IDs for agent-produced claims and recaps."""

from __future__ import annotations

import threading
from collections import defaultdict


class ClaimIdAllocator:
    """Allocate claim and recap IDs monotonically within one pipeline instance."""

    def __init__(self) -> None:
        self._next: dict[tuple[str, str], int] = defaultdict(lambda: 1)
        self._lock = threading.Lock()

    def allocate(self, kind: str, match_id: str) -> str:
        prefix = {"claim": "cl_", "verdict": "vd_", "recap": "rc_"}.get(kind)
        if prefix is None:
            raise ValueError(f"unsupported agent ID kind {kind!r}")
        if not match_id:
            raise ValueError("match_id must be non-empty")
        with self._lock:
            number = self._next[(kind, match_id)]
            if number > 9_999_999:
                raise OverflowError(f"{kind} ID sequence exhausted for {match_id}")
            self._next[(kind, match_id)] += 1
        return f"{prefix}{number:07d}"

    def observe(self, kind: str, match_id: str, identifier: str) -> None:
        """Advance the sequence past an id already persisted elsewhere (restart safety)."""
        prefix = {"claim": "cl_", "verdict": "vd_", "recap": "rc_"}.get(kind)
        if prefix is None:
            raise ValueError(f"unsupported agent ID kind {kind!r}")
        if not identifier.startswith(prefix):
            raise ValueError(f"{identifier!r} is not a {kind} id")
        number = int(identifier[len(prefix) :])
        with self._lock:
            if number >= self._next[(kind, match_id)]:
                self._next[(kind, match_id)] = number + 1
