"""Wall and monotonic clocks (SDD 6.2, 15.1).

Every audit event carries both a wall-clock timestamp (``ts``, ISO 8601 with
milliseconds and UTC offset) and a ``CLOCK_MONOTONIC`` reading (``mono_ns``).
The wall clock can be wrong on a Pi without an RTC battery, so ordering and
durations always come from the monotonic clock.

Components take a ``Clock`` instead of calling ``time`` directly so that tests
and the simulation backend can supply a deterministic clock.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta, timezone
from typing import Protocol


class Clock(Protocol):
    def now(self) -> datetime:
        """Current wall-clock time, timezone-aware."""
        ...

    def mono_ns(self) -> int:
        """Current ``CLOCK_MONOTONIC`` reading in nanoseconds."""
        ...


class SystemClock:
    """The real clocks of the machine."""

    def now(self) -> datetime:
        return datetime.now().astimezone()

    def mono_ns(self) -> int:
        return time.monotonic_ns()


class FakeClock:
    """A manually driven clock for tests and simulation.

    Both clocks advance together when ``advance`` is called. ``set_wall``
    moves only the wall clock, like an operator correcting the date.
    """

    def __init__(
        self,
        start: datetime | None = None,
        mono_start_ns: int = 1_000_000_000,
    ) -> None:
        if start is None:
            start = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone(timedelta(hours=-3)))
        if start.tzinfo is None:
            raise ValueError("FakeClock needs a timezone-aware start time")
        self._wall = start
        self._mono = mono_start_ns

    def now(self) -> datetime:
        return self._wall

    def mono_ns(self) -> int:
        return self._mono

    def advance(self, seconds: float) -> None:
        if seconds < 0:
            raise ValueError("the monotonic clock cannot go backwards")
        self._wall += timedelta(seconds=seconds)
        self._mono += round(seconds * 1_000_000_000)

    def set_wall(self, when: datetime) -> None:
        if when.tzinfo is None:
            raise ValueError("wall time must be timezone-aware")
        self._wall = when


def format_ts(when: datetime) -> str:
    """Format a timestamp as in SDD 15.1: ``2026-12-02T13:40:13.512-03:00``."""
    if when.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware")
    text = when.isoformat(timespec="milliseconds")
    # isoformat writes "+00:00" for UTC, which is what we want; never "Z".
    return text


def parse_ts(text: str) -> datetime:
    """Parse a timestamp written by ``format_ts``. Raises ``ValueError``."""
    when = datetime.fromisoformat(text)
    if when.tzinfo is None:
        raise ValueError(f"timestamp without UTC offset: {text!r}")
    return when


__all__ = ["UTC", "Clock", "FakeClock", "SystemClock", "format_ts", "parse_ts"]
