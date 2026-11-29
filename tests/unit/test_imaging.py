"""Imaging Engine: reader, hashing, sinks, verification (SDD 14, FR-007 to FR-010A)."""

from __future__ import annotations

import errno
import hashlib
import os
import shutil
import threading
from pathlib import Path

import pytest

from fieldimager.imaging import pipeline, sinks
from fieldimager.imaging.pipeline import (
    Aborted,
    RateMeter,
    ReadLimitExceeded,
    ReadStats,
    SourceReader,
    hash_file,
    run_pipeline,
)

SECTOR = 512


@pytest.fixture
def image(tmp_path) -> Path:
    path = tmp_path / "source.bin"
    path.write_bytes(os.urandom(3 * 1024 * 1024 + 7 * SECTOR))  # not a multiple of the block
    return path


def reader(path: Path, limit: int = 100, block: int = 1 << 20) -> SourceReader:
    return SourceReader(str(path), path.stat().st_size, SECTOR, block, limit, ReadStats())


@pytest.mark.req("FR-007", "FR-009", "SR-001")
def test_raw_pipeline_copies_and_hashes_the_stream(tmp_path, image):
    sink = sinks.RawSink(tmp_path / "out", "img")
    seen = []
    hashes, files = run_pipeline(
        reader(image), sink, True, threading.Event(), lambda *a: seen.append(a)
    )
    data = image.read_bytes()
    assert hashes.sha256 == hashlib.sha256(data).hexdigest()
    assert hashes.md5 == hashlib.md5(data, usedforsecurity=False).hexdigest()
    assert files == [str(tmp_path / "out" / "img.dd")]
    assert Path(files[0]).read_bytes() == data
    assert seen[-1][0] == len(data)
    assert not (tmp_path / "out" / "img.dd.part").exists()


@pytest.mark.req("FR-009B")
def test_unreadable_sectors_are_retried_then_zero_filled(tmp_path, image, monkeypatch):
    bad = {2050, 2051, 4000}  # LBAs that always fail
    real = os.pread

    def flaky(fd, size, offset):
        first, last = offset // SECTOR, (offset + size - 1) // SECTOR
        if any(first <= lba <= last for lba in bad):
            raise OSError(errno.EIO, "Input/output error")
        return real(fd, size, offset)

    monkeypatch.setattr(pipeline.os, "pread", flaky)
    src = reader(image)
    sink = sinks.RawSink(tmp_path, "img")
    hashes, _ = run_pipeline(src, sink, False, threading.Event(), lambda *a: None)
    expected = bytearray(image.read_bytes())
    for lba in bad:
        expected[lba * SECTOR : (lba + 1) * SECTOR] = bytes(SECTOR)
    assert hashes.sha256 == hashlib.sha256(expected).hexdigest()
    assert src.stats.bad_sectors == 3
    assert src.stats.bad_ranges == [(2050, 2), (4000, 1)]
    assert (tmp_path / "img.dd").read_bytes() == bytes(expected)


@pytest.mark.req("FR-009B")
def test_too_many_unreadable_sectors_stop_the_acquisition(tmp_path, image, monkeypatch):
    monkeypatch.setattr(
        pipeline.os, "pread", lambda fd, size, off: (_ for _ in ()).throw(OSError(errno.EIO, "x"))
    )
    sink = sinks.RawSink(tmp_path, "img")
    with pytest.raises(ReadLimitExceeded):
        run_pipeline(reader(image, limit=10), sink, False, threading.Event(), lambda *a: None)
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith("img")] == ["img.dd.INCOMPLETE"]


@pytest.mark.req("FR-010A")
def test_abort_renames_the_partial_raw_file(tmp_path, image):
    stop = threading.Event()
    sink = sinks.RawSink(tmp_path, "img")
    with pytest.raises(Aborted):
        run_pipeline(reader(image, block=SECTOR * 8), sink, False, stop, lambda *a: stop.set())
    assert (tmp_path / "img.dd.INCOMPLETE").exists()
    assert not (tmp_path / "img.dd").exists()


@pytest.mark.req("FR-007")
def test_write_errors_become_sink_errors(tmp_path, image, monkeypatch):
    sink = sinks.RawSink(tmp_path, "img")
    monkeypatch.setattr(
        sinks.os,
        "write",
        lambda fd, data: (_ for _ in ()).throw(OSError(errno.ENOSPC, "No space left on device")),
    )
    with pytest.raises(pipeline.SinkError, match="No space left"):
        run_pipeline(reader(image), sink, False, threading.Event(), lambda *a: None)


@pytest.mark.req("FR-009A")
def test_hash_file_rereads_what_was_written(tmp_path, image):
    stop = threading.Event()
    hashes = hash_file([str(image)], image.stat().st_size, True, stop, lambda *a: None)
    assert hashes.sha256 == hashlib.sha256(image.read_bytes()).hexdigest()
    stop.set()
    with pytest.raises(Aborted):
        hash_file([str(image)], 1, False, stop, lambda *a: None)


@pytest.mark.req("FR-010")
def test_rate_meter_is_a_moving_average():
    meter = RateMeter(window=5)
    assert meter.add(0.0, 0) == 0
    assert meter.add(1.0, 100) == pytest.approx(100)
    assert meter.add(10.0, 1000) == pytest.approx(900 / 9)
    assert meter.add(20.0, 1100) == pytest.approx(10)


def test_block_must_be_a_multiple_of_the_sector(image):
    with pytest.raises(ValueError):
        SourceReader(str(image), 10, 512, 1000, 0, ReadStats())


# -- E01 ------------------------------------------------------------------------------------


def e01_options(total: int) -> sinks.E01Options:
    return sinks.E01Options(
        case="Caso São Paulo\n#1",
        evidence="EV-1",
        examiner="Dâniel",
        description="",
        notes="",
        compression="fast",
        segment_bytes=1 << 20,
        total_bytes=total,
        sector=SECTOR,
    )


@pytest.mark.req("FR-008", "SR-014")
def test_e01_command_line_uses_list_arguments_and_ascii_headers(tmp_path):
    sink = sinks.E01Sink(tmp_path, "img", e01_options(4096))
    argv = sink.argv()
    assert argv[0].endswith("ewfacquirestream")
    assert "-B" not in argv and argv[argv.index("-P") + 1] == "512"
    assert argv[argv.index("-C") + 1] == "Caso Sao Paulo #1"
    assert argv[argv.index("-e") + 1] == "Daniel"
    assert argv[argv.index("-D") + 1] == "-"
    assert sinks.header_text("x" * 300) == "x" * 256


needs_ewf = pytest.mark.skipif(shutil.which("ewfacquirestream") is None, reason="needs ewf-tools")


@needs_ewf
@pytest.mark.req("FR-008", "FR-009A")
def test_e01_sink_and_ewfverify(tmp_path, image):
    size = image.stat().st_size
    sink = sinks.E01Sink(
        tmp_path, "img", e01_options(size), binary=shutil.which("ewfacquirestream")
    )
    hashes, files = run_pipeline(reader(image), sink, True, threading.Event(), lambda *a: None)
    assert Path(files[0]).name == "img.E01" and len(files) >= 3
    assert sink.returncode == 0
    percents = []
    result = sinks.ewfverify(
        Path(files[0]), threading.Event(), percents.append, binary=shutil.which("ewfverify")
    )
    assert result.returncode == 0
    assert result.get("SHA256", "calculated") == hashes.sha256
    assert result.get("MD5", "stored") == result.get("MD5", "calculated") == hashes.md5
    assert sinks.tool_version(shutil.which("ewfacquirestream")).isdigit()


@needs_ewf
@pytest.mark.req("FR-010A")
def test_e01_abort_kills_the_tool_and_marks_segments(tmp_path, image):
    stop = threading.Event()
    sink = sinks.E01Sink(
        tmp_path, "img", e01_options(image.stat().st_size), binary=shutil.which("ewfacquirestream")
    )
    with pytest.raises(Aborted):
        run_pipeline(reader(image, block=SECTOR * 64), sink, False, stop, lambda *a: stop.set())
    assert all(p.name.endswith(".INCOMPLETE") for p in tmp_path.glob("img.E*"))


def test_missing_ewf_tool_is_a_sink_error(tmp_path):
    sink = sinks.E01Sink(tmp_path, "img", e01_options(1), binary=str(tmp_path / "nope"))
    with pytest.raises(pipeline.SinkError):
        sink.open()
    assert sinks.tool_version(str(tmp_path / "nope")) == ""
