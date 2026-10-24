"""Session-scoped contract fixtures for the stats lane tests."""

from __future__ import annotations

import pytest
from support import VALID, load_events, load_json


@pytest.fixture(scope="session")
def fixture_events() -> list[dict]:
    return load_events()


@pytest.fixture(scope="session")
def fixture_snapshots() -> list[dict]:
    return load_json(VALID / "snapshots.json")
