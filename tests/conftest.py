"""Shared test fixtures."""

import pytest

from fieldimager.core.clock import FakeClock


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def session_id() -> str:
    return "01JE5K7Q3M8V2T6N4R9W0XYZAB"
