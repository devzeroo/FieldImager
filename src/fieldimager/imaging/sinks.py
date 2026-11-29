"""Image sinks: RAW file and ``ewfacquirestream`` (SDD 14.2 to 14.4)."""

from __future__ import annotations

import contextlib
import os
import re
import subprocess
import threading
import unicodedata
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from fieldimager.imaging.pipeline import Aborted, SinkError

FSYNC_EVERY = 1 << 30
INCOMPLETE = ".INCOMPLETE"
EWFACQUIRESTREAM = "/usr/bin/ewfacquirestream"
EWFVERIFY = "/usr/bin/ewfverify"
TEXT_LIMIT = 256


class RawSink:
    """Writes ``<name>.dd.part``; ``<name>.dd`` when complete, ``.dd.INCOMPLETE`` otherwise."""

    def __init__(self, directory: Path, base_name: str) -> None:
        self.final = directory / f"{base_name}.dd"
        self.part = directory / f"{base_name}.dd.part"
        self.fd = -1
        self.since_sync = 0

    def open(self) -> None:
        self.final.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.fd = os.open(self.part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o644)
        except OSError as exc:
            raise SinkError(f"cannot create {self.part.name}: {exc.strerror}") from None

    def write(self, block: memoryview) -> None:
        view = block
        try:
            while view:
                written = os.write(self.fd, view)
                view = view[written:]
            self.since_sync += len(block)
            if self.since_sync >= FSYNC_EVERY:
                os.fsync(self.fd)
                self.since_sync = 0
        except OSError as exc:
            raise SinkError(f"write failed: {exc.strerror}") from None

    def close(self) -> list[str]:
        try:
            os.fsync(self.fd)
            os.close(self.fd)
            self.fd = -1
            os.replace(self.part, self.final)
            _fsync_dir(self.final.parent)
        except OSError as exc:
            raise SinkError(f"could not finish the image: {exc.strerror}") from None
        return [str(self.final)]

    def abort(self) -> list[str]:
        if self.fd >= 0:
            with contextlib.suppress(OSError):
                os.fsync(self.fd)
            with contextlib.suppress(OSError):
                os.close(self.fd)
            self.fd = -1
        renamed = []
        for path in (self.part, self.final):
            if path.exists():
                target = self.final.with_name(self.final.name + INCOMPLETE)
                with contextlib.suppress(OSError):
                    os.replace(path, target)
                    renamed.append(str(target))
        return renamed


def _fsync_dir(directory: Path) -> None:
    fd = os.open(directory, os.O_RDONLY | os.O_CLOEXEC)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def header_text(text: str) -> str:
    """E01 header fields: ASCII only (codepage ascii), no control characters, at most 256."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    plain = "".join(c if c.isprintable() else " " for c in plain)
    return " ".join(plain.split())[:TEXT_LIMIT]


@dataclass
class E01Options:
    case: str
    evidence: str
    examiner: str
    description: str
    notes: str
    compression: str  # none, fast, best
    segment_bytes: int
    total_bytes: int
    sector: int


@dataclass
class E01Sink:
    """Feeds ``ewfacquirestream`` on stdin; its output lines are kept for ``E01_TOOL_OUTPUT``."""

    directory: Path
    base_name: str
    options: E01Options
    binary: str = EWFACQUIRESTREAM
    proc: subprocess.Popen[bytes] | None = None
    output: deque[str] = field(default_factory=lambda: deque(maxlen=200))
    returncode: int | None = None
    _reader: threading.Thread | None = None

    def argv(self) -> list[str]:
        o = self.options
        return [
            self.binary,
            "-t",
            str(self.directory / self.base_name),
            "-f",
            "encase6",
            "-c",
            o.compression if o.compression in ("none", "fast", "best") else "fast",
            "-S",
            str(o.segment_bytes),
            # No -B: ewfacquirestream 20140814 writes an unverifiable image when -B is not a
            # multiple of the chunk size (32 KiB). The stream length is the media size anyway.
            "-P",
            str(o.sector),
            "-m",
            "fixed",
            "-M",
            "physical",
            "-d",
            "sha256",
            "-C",
            header_text(o.case) or "-",
            "-E",
            header_text(o.evidence) or "-",
            "-e",
            header_text(o.examiner) or "-",
            "-D",
            header_text(o.description) or "-",
            "-N",
            header_text(o.notes) or "-",
            "-q",
        ]

    def open(self) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        try:
            self.proc = subprocess.Popen(  # noqa: S603 - fixed binary, list arguments
                self.argv(),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                cwd=self.directory,
                close_fds=True,
            )
        except OSError as exc:
            raise SinkError(f"cannot start ewfacquirestream: {exc.strerror}") from None
        self._reader = threading.Thread(target=self._collect, name="fi-e01-out", daemon=True)
        self._reader.start()

    def _collect(self) -> None:
        if self.proc is None or self.proc.stdout is None:  # pragma: no cover
            return
        for raw in self.proc.stdout:
            line = raw.decode("utf-8", "replace").rstrip()
            if line:
                self.output.append(line)

    def write(self, block: memoryview) -> None:
        if self.proc is None or self.proc.stdin is None:  # pragma: no cover
            raise SinkError("ewfacquirestream is not running")
        try:
            self.proc.stdin.write(block)
        except (BrokenPipeError, OSError):
            self._wait()
            raise SinkError(
                f"ewfacquirestream stopped (exit code {self.returncode}): {self.last_output()}"
            ) from None

    def close(self) -> list[str]:
        if self.proc is None or self.proc.stdin is None:  # pragma: no cover
            raise SinkError("ewfacquirestream is not running")
        with contextlib.suppress(OSError):
            self.proc.stdin.close()
        self._wait()
        if self.returncode != 0:
            raise SinkError(
                f"ewfacquirestream exited with code {self.returncode}: {self.last_output()}"
            )
        files = self.segments()
        if not files:
            raise SinkError("ewfacquirestream wrote no segment files")
        return [str(p) for p in files]

    def abort(self) -> list[str]:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.kill()
        self._wait()
        renamed = []
        for path in self.segments():
            target = path.with_name(path.name + INCOMPLETE)
            with contextlib.suppress(OSError):
                os.replace(path, target)
                renamed.append(str(target))
        return renamed

    def _wait(self) -> None:
        if self.proc is None:
            return
        with contextlib.suppress(OSError):
            if self.proc.stdin:
                self.proc.stdin.close()
        try:
            self.returncode = self.proc.wait(timeout=600)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.returncode = self.proc.wait()
        if self._reader:
            self._reader.join(timeout=5)
        if self.proc.stdout:
            self.proc.stdout.close()

    def segments(self) -> list[Path]:
        pattern = re.compile(re.escape(self.base_name) + r"\.E[0-9A-Z]{2}$")
        return sorted(p for p in self.directory.iterdir() if pattern.match(p.name))

    def last_output(self) -> str:
        return self.output[-1] if self.output else "no output"


# -- ewfverify (FR-009A) -------------------------------------------------------------------

_HASH_LINE = re.compile(r"^(MD5|SHA1|SHA256) hash (stored in file|calculated over data):\s+(\S+)")
_STATUS = re.compile(r"Status: at (\d+)%")


@dataclass
class EwfVerifyResult:
    returncode: int
    hashes: dict[str, str]
    output: list[str]

    def get(self, alg: str, kind: str) -> str:
        return self.hashes.get(f"{alg}:{kind}", "")


def ewfverify(
    first_segment: Path,
    stop: threading.Event,
    on_percent=None,
    binary: str = EWFVERIFY,
) -> EwfVerifyResult:
    proc = subprocess.Popen(  # noqa: S603 - fixed binary, list arguments
        [binary, "-d", "sha256", str(first_segment)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        close_fds=True,
    )
    lines: list[str] = []
    hashes: dict[str, str] = {}

    def watch() -> None:
        while proc.poll() is None:
            if stop.wait(0.5):
                with contextlib.suppress(OSError):
                    proc.kill()
                return

    watcher = threading.Thread(target=watch, name="fi-ewfverify-stop", daemon=True)
    watcher.start()
    if proc.stdout is not None:
        for raw in proc.stdout:
            line = raw.strip()
            if not line:
                continue
            lines.append(line)
            match = _HASH_LINE.match(line)
            if match:
                kind = "stored" if match.group(2).startswith("stored") else "calculated"
                hashes[f"{match.group(1)}:{kind}"] = match.group(3).lower()
            status = _STATUS.search(line)
            if status and on_percent:
                on_percent(int(status.group(1)))
        proc.stdout.close()
    code = proc.wait()
    watcher.join(timeout=2)
    if stop.is_set():
        raise Aborted
    return EwfVerifyResult(code, hashes, lines[-50:])


def tool_version(binary: str) -> str:
    """``ewfacquirestream 20140814`` → ``20140814``; ``""`` when missing."""
    try:
        out = subprocess.run(  # noqa: S603 - fixed binary, list arguments
            [binary, "-V"], capture_output=True, text=True, timeout=10, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    for line in (out.stdout + out.stderr).splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] == Path(binary).name:
            return parts[1]
    return ""
