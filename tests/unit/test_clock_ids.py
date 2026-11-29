from datetime import UTC, datetime, timedelta, timezone

import pytest

from fieldimager.core.clock import FakeClock, SystemClock, format_ts, parse_ts
from fieldimager.core.ids import is_ulid, new_ulid, session_dir_name


@pytest.mark.req("NFR-006")
def test_format_ts_has_milliseconds_and_offset():
    when = datetime(2026, 12, 2, 13, 40, 13, 512_345, tzinfo=timezone(timedelta(hours=-3)))
    assert format_ts(when) == "2026-12-02T13:40:13.512-03:00"
    assert format_ts(when.astimezone(UTC)) == "2026-12-02T16:40:13.512+00:00"
    assert parse_ts(format_ts(when)) == when.replace(microsecond=512_000)


def test_naive_timestamps_are_refused():
    with pytest.raises(ValueError):
        format_ts(datetime(2026, 1, 1))
    with pytest.raises(ValueError):
        parse_ts("2026-01-01T00:00:00.000")


def test_fake_clock_advances_both_clocks():
    clock = FakeClock()
    wall, mono = clock.now(), clock.mono_ns()
    clock.advance(1.5)
    assert clock.now() - wall == timedelta(seconds=1.5)
    assert clock.mono_ns() - mono == 1_500_000_000
    with pytest.raises(ValueError):
        clock.advance(-1)
    clock.set_wall(wall)
    assert clock.mono_ns() - mono == 1_500_000_000
    with pytest.raises(ValueError):
        clock.set_wall(datetime(2026, 1, 1))
    with pytest.raises(ValueError):
        FakeClock(datetime(2026, 1, 1))


def test_system_clock_is_aware_and_monotonic():
    clock = SystemClock()
    assert clock.now().tzinfo is not None
    first = clock.mono_ns()
    assert clock.mono_ns() >= first


def test_ulid_encodes_time_and_sorts():
    clock = FakeClock(datetime(2026, 12, 2, 13, 40, 13, tzinfo=UTC))
    first = new_ulid(clock)
    clock.advance(0.002)
    second = new_ulid(clock)
    assert is_ulid(first) and is_ulid(second)
    assert first < second
    assert not is_ulid("01JE5K")
    assert not is_ulid("01JE5K7Q3M8V2T6N4R9W0XYZAI")  # I is not Crockford base32


def test_session_dir_name():
    started = datetime(2026, 12, 2, 13, 40, 13)
    name = session_dir_name("01JE5K7Q3M8V2T6N4R9W0XYZAB", started)
    assert name == "FI_20261202-134013_01JE5K"
    with pytest.raises(ValueError):
        session_dir_name("../etc", started)
