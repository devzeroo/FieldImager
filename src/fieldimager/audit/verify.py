"""Audit log verification (SDD 15.2, 15.3; acceptance criterion 13).

``verify_log`` re-reads a log line by line and checks, for every event:

- the line is complete, valid UTF-8 and canonical JSON (no duplicate keys,
  no extra whitespace, no unknown fields);
- field types, the event name (catalog) and the severity;
- ``seq`` is continuous from 1 and ``session`` never changes;
- ``prev`` links to the previous event (the genesis hash for the first);
- ``hash`` is the recomputed chain hash;
- the log starts with ``SESSION_OPENED`` and nothing follows ``SESSION_CLOSED``.

The chain alone cannot reveal that events were cut off the end, so the last
hash is also compared with the anchor file (``audit_log.sha256``) and, if
given, with the hash prefix the operator noted on screen S7.

After an error the checker resynchronises on the recorded values, so one
modified line is reported once instead of breaking every following line.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fieldimager.audit import chain
from fieldimager.audit.events import FIRST_EVENT, LAST_EVENT, Severity, is_known
from fieldimager.audit.log import ANCHOR_HEADER
from fieldimager.core.clock import parse_ts
from fieldimager.core.ids import is_ulid

REQUIRED_FIELDS = frozenset(
    {"seq", "ts", "mono_ns", "session", "event", "sev", "data", "prev", "hash"}
)
OPTIONAL_FIELDS = frozenset({"state", "port", "dev", "id_path"})
MIN_PREFIX_LEN = 8

_HEX64 = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class Problem:
    line: int | None
    message: str

    def __str__(self) -> str:
        return f"line {self.line}: {self.message}" if self.line else self.message


@dataclass
class Report:
    path: Path
    events: int = 0
    session: str | None = None
    final_hash: str | None = None
    file_sha256: str | None = None
    closed: bool = False
    anchor_checked: bool = False
    prefix_checked: bool = False
    errors: list[Problem] = field(default_factory=list)
    warnings: list[Problem] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        """No integrity error was found."""
        return not self.errors

    @property
    def complete(self) -> bool:
        """Valid, closed, and its end is anchored (truncation ruled out)."""
        return self.valid and self.closed and (self.anchor_checked or self.prefix_checked)

    def error(self, line: int | None, message: str) -> None:
        self.errors.append(Problem(line, message))

    def warn(self, line: int | None, message: str) -> None:
        self.warnings.append(Problem(line, message))

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "valid": self.valid,
            "complete": self.complete,
            "events": self.events,
            "session": self.session,
            "final_hash": self.final_hash,
            "file_sha256": self.file_sha256,
            "closed": self.closed,
            "anchor_checked": self.anchor_checked,
            "prefix_checked": self.prefix_checked,
            "errors": [{"line": p.line, "message": p.message} for p in self.errors],
            "warnings": [{"line": p.line, "message": p.message} for p in self.warnings],
        }


@dataclass(frozen=True)
class AnchorFile:
    session: str | None
    events: int | None
    final_hash: str | None
    file_sha256: str
    log_name: str


class AnchorFormatError(ValueError):
    pass


def parse_anchor(text: str) -> AnchorFile:
    """Parse ``audit_log.sha256`` as written by ``Anchor.render``."""
    lines = text.splitlines()
    if not lines or lines[0] != ANCHOR_HEADER:
        raise AnchorFormatError("missing anchor header")
    meta: dict[str, str] = {}
    sums: list[tuple[str, str]] = []
    for line in lines[1:]:
        if line.startswith("# "):
            key, _, value = line[2:].partition(" ")
            if key in meta:
                raise AnchorFormatError(f"duplicate anchor field {key!r}")
            meta[key] = value
        elif line:
            digest, sep, name = line.partition("  ")
            if not sep or not _HEX64.match(digest) or not name:
                raise AnchorFormatError(f"bad checksum line: {line!r}")
            sums.append((digest, name))
    if len(sums) != 1:
        raise AnchorFormatError("anchor must hold exactly one checksum line")
    events = meta.get("events")
    if events is not None and not events.isdigit():
        raise AnchorFormatError("anchor event count is not a number")
    final = meta.get("final_hash")
    if final is not None and not _HEX64.match(final):
        raise AnchorFormatError("anchor final hash is not a SHA-256 hex digest")
    return AnchorFile(
        session=meta.get("session"),
        events=int(events) if events is not None else None,
        final_hash=final,
        file_sha256=sums[0][0],
        log_name=sums[0][1],
    )


def normalize_prefix(text: str) -> str:
    """Accept a noted hash prefix with spaces or dashes, in any case."""
    return re.sub(r"[\s\-]", "", text).lower()


def verify_log(
    path: Path,
    *,
    anchor: Path | None = None,
    expect_final: str | None = None,
) -> Report:
    """Verify ``path``. Never raises for content problems; see ``Report``."""
    path = Path(path)
    report = Report(path=path)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        report.error(None, f"cannot read log: {exc.strerror or exc}")
        return report
    report.file_sha256 = hashlib.sha256(raw).hexdigest()

    _check_lines(raw, report)

    if anchor is not None:
        _check_anchor(anchor, path, report)
    if expect_final is not None:
        _check_prefix(expect_final, report)
    if report.valid and not report.closed:
        report.warn(None, f"log does not end with {LAST_EVENT}: session was not closed")
    if report.valid and not (report.anchor_checked or report.prefix_checked):
        report.warn(None, "end of log not anchored: removal of final events cannot be ruled out")
    return report


def _check_lines(raw: bytes, report: Report) -> None:
    if not raw:
        report.error(None, "log is empty")
        return
    chunks = raw.split(b"\n")
    tail = chunks.pop()  # bytes after the last newline
    if tail:
        chunks.append(tail)

    expected_seq = 1
    expected_prev: str | None = None
    last_mono: int | None = None
    after_close = False

    for number, chunk in enumerate(chunks, start=1):
        if number == len(chunks) and tail:
            report.error(number, "final line is incomplete (no newline): torn write?")
        record = _parse_line(chunk, number, report)
        if record is None:
            expected_prev = None  # cannot check the link of the next line
            expected_seq += 1
            continue
        report.events += 1

        session = record["session"]
        if number == 1 or report.session is None:
            report.session = session
            if number == 1:
                expected_prev = chain.genesis(session)
        elif session != report.session:
            report.error(number, f"session changed from {report.session} to {session}")

        if record["seq"] != expected_seq:
            report.error(number, f"sequence number {record['seq']}, expected {expected_seq}")
        expected_seq = record["seq"] + 1

        if expected_prev is not None and record["prev"] != expected_prev:
            report.error(number, "prev does not match the previous event (removed or reordered?)")
        computed = chain.event_hash(record["prev"], record)
        if computed != record["hash"]:
            report.error(number, "hash mismatch: event content was modified")
        expected_prev = record["hash"]

        event = record["event"]
        if number == 1 and event != FIRST_EVENT:
            report.error(number, f"first event is {event}, expected {FIRST_EVENT}")
        if after_close:
            report.error(number, f"event after {LAST_EVENT}")
        if event == LAST_EVENT:
            after_close = True

        if last_mono is not None and record["mono_ns"] < last_mono:
            report.warn(number, "monotonic clock went backwards (reboot during the session?)")
        last_mono = record["mono_ns"]
        report.final_hash = record["hash"]
        report.closed = event == LAST_EVENT


def _parse_line(chunk: bytes, number: int, report: Report) -> dict[str, Any] | None:
    try:
        text = chunk.decode("utf-8")
    except UnicodeDecodeError:
        report.error(number, "line is not valid UTF-8")
        return None
    try:
        record = json.loads(text, object_pairs_hook=_no_duplicates, parse_constant=_no_constant)
    except (ValueError, _DuplicateKey) as exc:
        report.error(number, f"line is not valid JSON: {exc}")
        return None
    if not isinstance(record, dict):
        report.error(number, "line is not a JSON object")
        return None

    keys = set(record)
    missing = REQUIRED_FIELDS - keys
    if missing:
        report.error(number, f"missing field(s): {', '.join(sorted(missing))}")
        return None
    extra = keys - REQUIRED_FIELDS - OPTIONAL_FIELDS
    if extra:
        report.error(number, f"unknown field(s): {', '.join(sorted(extra))}")

    problems = list(_type_problems(record))
    for message in problems:
        report.error(number, message)
    if problems:
        return None
    if chain.canonical(record) != text:
        report.error(number, "line is not in canonical form (bytes were edited)")
    return record


def _type_problems(record: dict[str, Any]) -> list[str]:
    problems = []
    for key in ("seq", "mono_ns"):
        value = record[key]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            problems.append(f"{key} must be a non-negative integer")
    for key in ("ts", "session", "event", "sev", "prev", "hash"):
        if not isinstance(record[key], str):
            problems.append(f"{key} must be a string")
    for key in OPTIONAL_FIELDS & set(record):
        if not isinstance(record[key], str):
            problems.append(f"{key} must be a string")
    if not isinstance(record["data"], dict):
        problems.append("data must be an object")
    if problems:
        return problems

    try:
        parse_ts(record["ts"])
    except ValueError:
        problems.append(f"bad timestamp {record['ts']!r}")
    if not is_ulid(record["session"]):
        problems.append(f"session is not a ULID: {record['session']!r}")
    if not is_known(record["event"]):
        problems.append(f"unknown event {record['event']!r}")
    if record["sev"] not in Severity.__members__:
        problems.append(f"unknown severity {record['sev']!r}")
    for key in ("prev", "hash"):
        if not _HEX64.match(record[key]):
            problems.append(f"{key} is not a SHA-256 hex digest")
    return problems


def _check_anchor(anchor: Path, log_path: Path, report: Report) -> None:
    try:
        parsed = parse_anchor(anchor.read_text(encoding="utf-8"))
    except OSError as exc:
        report.error(None, f"cannot read anchor {anchor}: {exc.strerror or exc}")
        return
    except (UnicodeDecodeError, AnchorFormatError) as exc:
        report.error(None, f"anchor {anchor} is malformed: {exc}")
        return

    ok = True
    if parsed.log_name != log_path.name:
        report.warn(None, f"anchor names {parsed.log_name!r}, checking {log_path.name!r}")
    if parsed.file_sha256 != report.file_sha256:
        report.error(None, "anchor: file SHA-256 differs (log changed after closing)")
        ok = False
    if parsed.final_hash is None:
        report.error(None, "anchor has no final hash")
        ok = False
    elif parsed.final_hash != report.final_hash:
        report.error(None, "anchor: final chain hash differs (log truncated or replaced)")
        ok = False
    if parsed.events is not None and parsed.events != report.events:
        report.error(None, f"anchor: {parsed.events} events recorded, {report.events} found")
        ok = False
    if parsed.session is not None and parsed.session != report.session:
        report.error(None, "anchor: session id differs")
        ok = False
    report.anchor_checked = ok


def _check_prefix(expect_final: str, report: Report) -> None:
    prefix = normalize_prefix(expect_final)
    if len(prefix) < MIN_PREFIX_LEN or not re.fullmatch(r"[0-9a-f]+", prefix):
        report.error(None, f"expected final hash must be at least {MIN_PREFIX_LEN} hex characters")
        return
    if report.final_hash is None or not report.final_hash.startswith(prefix):
        report.error(None, "final chain hash does not match the noted value")
        return
    report.prefix_checked = True


class _DuplicateKey(ValueError):
    pass


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKey(f"duplicate key {key!r}")
        result[key] = value
    return result


def _no_constant(name: str) -> Any:
    raise ValueError(f"{name} is not allowed")
