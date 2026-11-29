"""Imaging Engine: reader → hasher → sink, in three threads (SDD 14.1, FR-007 to FR-009B).

* The reader opens the SOURCE ``O_RDONLY | O_CLOEXEC`` (SR-001), reads in
  blocks with ``posix_fadvise(SEQUENTIAL)`` and drops what it read from the
  page cache. On a read error it re-reads the block sector by sector, two
  attempts per sector, and fills sectors that still fail with zeros.
* The hasher computes SHA-256 (and MD5 when asked) over the delivered stream.
* The sink writes it (``RawSink`` or ``E01Sink``).

Bounded queues (8 blocks) keep memory flat. Everything runs in plain threads;
the async backend waits for the result in an executor.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import os
import queue
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

QUEUE_BLOCKS = 8
RETRIES = 2
RATE_WINDOW_S = 5.0


class ReadLimitExceeded(Exception):
    def __init__(self, bad: int, limit: int, lba: int, count: int) -> None:
        super().__init__(f"{bad} unreadable sectors, more than the limit of {limit}")
        self.bad, self.limit, self.lba, self.count = bad, limit, lba, count


class SinkError(Exception):
    """The image could not be written (``WRITE_ERROR``)."""


class Aborted(Exception):
    pass


class Sink(Protocol):
    def open(self) -> None: ...
    def write(self, block: memoryview) -> None: ...
    def close(self) -> list[str]: ...
    def abort(self) -> list[str]: ...


@dataclass
class Hashes:
    sha256: str
    md5: str | None


@dataclass
class ReadStats:
    bad_sectors: int = 0
    bad_ranges: list[tuple[int, int]] = field(default_factory=list)


@dataclass
class RateMeter:
    """Moving average over the last ``window`` seconds (FR-010)."""

    window: float = RATE_WINDOW_S
    samples: deque[tuple[float, int]] = field(default_factory=deque)

    def add(self, now: float, total: int) -> float:
        self.samples.append((now, total))
        while len(self.samples) > 2 and now - self.samples[0][0] > self.window:
            self.samples.popleft()
        t0, b0 = self.samples[0]
        return (total - b0) / (now - t0) if now > t0 else 0.0


Report = Callable[[int, float, int], None]  # bytes done, rate (B/s), bad sectors


class SourceReader:
    def __init__(
        self,
        node: str,
        size: int,
        sector: int,
        block: int,
        bad_limit: int,
        stats: ReadStats,
        on_bad: Callable[[int, int], None] | None = None,
    ) -> None:
        if block % sector:
            raise ValueError("block size must be a multiple of the sector size")
        self.node = node
        self.size = size
        self.sector = sector
        self.block = block
        self.bad_limit = bad_limit
        self.stats = stats
        self.on_bad = on_bad

    def blocks(self, stop: threading.Event):
        fd = os.open(self.node, os.O_RDONLY | os.O_CLOEXEC)
        try:
            _advise(fd, 0, 0, getattr(os, "POSIX_FADV_SEQUENTIAL", None))
            offset = 0
            while offset < self.size:
                if stop.is_set():
                    raise Aborted
                length = min(self.block, self.size - offset)
                try:
                    data = os.pread(fd, length, offset)
                    if len(data) != length:
                        data = self._fill(fd, offset, length, data)
                except OSError as exc:
                    if exc.errno not in (errno.EIO, errno.ENODATA, errno.EBADMSG, errno.ENXIO):
                        raise
                    data = self._sector_by_sector(fd, offset, length)
                _advise(fd, offset, length, getattr(os, "POSIX_FADV_DONTNEED", None))
                yield data
                offset += length
        finally:
            os.close(fd)

    def _fill(self, fd: int, offset: int, length: int, head: bytes) -> bytes:
        """A short read: finish the block sector by sector from where it stopped."""
        done = len(head) - len(head) % self.sector
        rest = self._sector_by_sector(fd, offset + done, length - done)
        return head[:done] + rest

    def _sector_by_sector(self, fd: int, offset: int, length: int) -> bytes:
        out = bytearray()
        run_start, run_count = -1, 0
        for pos in range(offset, offset + length, self.sector):
            size = min(self.sector, offset + length - pos)
            data = None
            for _ in range(RETRIES):
                try:
                    chunk = os.pread(fd, size, pos)
                except OSError:
                    continue
                if len(chunk) == size:
                    data = chunk
                    break
            if data is None:
                lba = pos // self.sector
                if run_count and run_start + run_count == lba:
                    run_count += 1
                else:
                    self._record(run_start, run_count)
                    run_start, run_count = lba, 1
                data = bytes(size)
            out += data
        self._record(run_start, run_count)
        return bytes(out)

    def _record(self, lba: int, count: int) -> None:
        if not count:
            return
        self.stats.bad_sectors += count
        self.stats.bad_ranges.append((lba, count))
        if self.on_bad:
            self.on_bad(lba, count)
        if self.stats.bad_sectors > self.bad_limit:
            raise ReadLimitExceeded(self.stats.bad_sectors, self.bad_limit, lba, count)


def _advise(fd: int, offset: int, length: int, advice: int | None) -> None:
    if advice is None:
        return
    with contextlib.suppress(OSError):
        os.posix_fadvise(fd, offset, length, advice)


def run_pipeline(
    reader: SourceReader,
    sink: Sink,
    md5: bool,
    stop: threading.Event,
    report: Report,
    report_every_s: float = 0.5,
) -> tuple[Hashes, list[str]]:
    """Read everything, hash it and hand it to the sink. Returns hashes and the files written.

    On any error or abort the sink is aborted (partial files are renamed
    ``.INCOMPLETE``) and the exception is raised in the caller's thread.
    """
    to_hash: queue.Queue[bytes | None] = queue.Queue(QUEUE_BLOCKS)
    to_sink: queue.Queue[bytes | None] = queue.Queue(QUEUE_BLOCKS)
    failure: list[BaseException] = []
    sha = hashlib.sha256()
    digest_md5 = hashlib.md5(usedforsecurity=False) if md5 else None

    def put(q: queue.Queue[bytes | None], item: bytes | None) -> bool:
        while True:
            if failure or (stop.is_set() and item is not None):
                return False
            try:
                q.put(item, timeout=0.2)
                return True
            except queue.Full:
                continue

    def get(q: queue.Queue[bytes | None]) -> bytes | None:
        while True:
            if failure:
                return None
            try:
                return q.get(timeout=0.2)
            except queue.Empty:
                continue

    def read_loop() -> None:
        try:
            for data in reader.blocks(stop):
                if not put(to_hash, data):
                    return
        except BaseException as exc:  # handed to the caller
            failure.append(exc)
        finally:
            put(to_hash, None)

    def hash_loop() -> None:
        try:
            while (data := get(to_hash)) is not None:
                sha.update(data)
                if digest_md5 is not None:
                    digest_md5.update(data)
                if not put(to_sink, data):
                    return
        except BaseException as exc:
            failure.append(exc)
        finally:
            put(to_sink, None)

    threads = [
        threading.Thread(target=read_loop, name="fi-reader", daemon=True),
        threading.Thread(target=hash_loop, name="fi-hasher", daemon=True),
    ]
    sink.open()
    for thread in threads:
        thread.start()
    meter = RateMeter()
    done = 0
    last = 0.0
    try:
        while (data := get(to_sink)) is not None:
            sink.write(memoryview(data))
            done += len(data)
            now = time.monotonic()
            rate = meter.add(now, done)
            if now - last >= report_every_s or done >= reader.size:
                last = now
                report(done, rate, reader.stats.bad_sectors)
        if failure:
            raise failure[0]
        if stop.is_set() and done < reader.size:
            raise Aborted
        if done != reader.size:
            raise SinkError(f"read {done} of {reader.size} bytes")
        files = sink.close()
    except BaseException:
        stop.set()
        for thread in threads:
            thread.join(timeout=10)
        sink.abort()
        raise
    for thread in threads:
        thread.join(timeout=10)
    return Hashes(sha.hexdigest(), digest_md5.hexdigest() if digest_md5 else None), files


def hash_file(
    paths: list[str],
    total: int,
    md5: bool,
    stop: threading.Event,
    report: Report,
    block: int = 4 << 20,
) -> Hashes:
    """Re-read written files from the media (cache dropped first) and hash them (FR-009A)."""
    sha = hashlib.sha256()
    digest_md5 = hashlib.md5(usedforsecurity=False) if md5 else None
    meter = RateMeter()
    done = 0
    last = 0.0
    for path in paths:
        fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC)
        try:
            _advise(fd, 0, 0, getattr(os, "POSIX_FADV_DONTNEED", None))
            _advise(fd, 0, 0, getattr(os, "POSIX_FADV_SEQUENTIAL", None))
            offset = 0
            while True:
                if stop.is_set():
                    raise Aborted
                data = os.pread(fd, block, offset)
                if not data:
                    break
                sha.update(data)
                if digest_md5 is not None:
                    digest_md5.update(data)
                _advise(fd, offset, len(data), getattr(os, "POSIX_FADV_DONTNEED", None))
                offset += len(data)
                done += len(data)
                now = time.monotonic()
                rate = meter.add(now, done)
                if now - last >= 0.5:
                    last = now
                    report(done, rate, 0)
        finally:
            os.close(fd)
    report(done, 0.0, 0)
    return Hashes(sha.hexdigest(), digest_md5.hexdigest() if digest_md5 else None)
