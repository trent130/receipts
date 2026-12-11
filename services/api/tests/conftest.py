"""Shared fixtures: a fake clock and an app wired to it (no real waiting)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from api.fixtures import load_world


class FakeClock:
    """Monotonic seconds plus a no-op sleep that advances them."""

    def __init__(self) -> None:
        self.now = 1000.0

    def time(self) -> float:
        return self.now

    def wall(self) -> float:
        return 1_700_000_000.0

    def sleep(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture(scope="session")
def world():
    return load_world()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def app(clock: FakeClock):
    return create_app(
        demo_mode=True,
        time_source=clock.time,
        wall_clock=clock.wall,
        sleep=clock.sleep,
    )


@pytest.fixture
def client(app):
    return TestClient(app)
