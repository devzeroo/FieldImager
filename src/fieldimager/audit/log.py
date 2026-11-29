"""Append-only, hash-chained session log (SDD 15.1 to 15.3).

One ``AuditLog`` exists per session. ``create`` writes ``SESSION_OPENED`` as
the first event, ``close`` writes ``SESSION_CLOSED`` as the last one and then
anchors the end of the chain in ``audit_log.sha256``.

Durability (SDD 15.2, NFR-004): ``CRITICAL`` events and the events in
``DURABLE_EVENTS`` are flushed with ``fsync`` before ``append`` returns. Other
events are written immediately but synced at most once per
``fsync_interval_s``; the daemon calls ``sync_if_due`` from its main loop so
that a quiet period never leaves events unsynced for long.

If a write fails (for example ``ENOSPC``), the log is marked as failed and
every later call raises ``AuditError``. The daemon must then stop the session:
continuing without an audit trail is not allowed (fail closed).
"""

from __future__ import annotations

import hashlib
import os
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fieldimager.audit import chain
from fieldimager.audit.events import (
    DURABLE_EVENTS,
    FIRST_EVENT,
    LAST_EVENT,
    Severity,
    is_known,
)
from fieldimager.core.clock import Clock, format_ts
from fieldimager.core.errors import AuditClosedError, AuditError, UnknownEventError
from fieldimager.core.ids import is_ulid

LOG_NAME = "audit_log.jsonl"
ANCHOR_SUFFIX = ".sha256"
ANCHOR_HEADER = "# FieldImager audit anchor v1"

_OPTIONAL_FIELDS = ("state", "port", "dev", "id_path")


@dataclass(frozen=True)
class Anchor:
    """The anchored end of a closed log (SDD 15.3)."""

    session: str
    events: int
    final_hash: str
    file_sha256: str
    log_name: str

    def render(self) -> str:
        """Content of ``audit_log.sha256``.

        The hash line is in ``sha256sum`` format, so ``sha256sum -c`` can check
        the file on any machine; the ``#`` lines are ignored by ``sha256sum``.
        """
        return (
            f"{ANCHOR_HEADER}\n"
            f"# session {self.session}\n"
            f"# events {self.events}\n"
            f"# final_hash {self.final_hash}\n"
            f"{self.file_sha256}  {self.log_name}\n"
        )


def anchor_path_for(log_path: Path) -> Path:
    return log_path.with_suffix(ANCHOR_SUFFIX)


class AuditLog:
    """Writer for one session's ``audit_log.jsonl``. Thread-safe."""

    def __init__(
        self,
        fd: int,
        path: Path,
        session: str,
        clock: Clock,
        fsync_interval_s: float,
    ) -> None:
        self._fd: int | None = fd
        self._path = path
        self._session = session
        self._clock = clock
        self._interval_ns = round(fsync_interval_s * 1_000_000_000)
        self._lock = threading.RLock()
        self._seq = 0
        self._prev = chain.genesis(session)
        self._dirty = False
        self._last_sync_ns = clock.mono_ns()
        self._failed: str | None = None
        self._anchor: Anchor | None = None

    # -- construction -------------------------------------------------------

    @classmethod
    def create(
        cls,
        path: Path,
        session: str,
        clock: Clock,
        *,
        data: Mapping[str, Any] | None = None,
        state: str | None = None,
        fsync_interval_s: float = 1.0,
    ) -> AuditLog:
        """Create a new log file and write ``SESSION_OPENED``.

        Refuses to touch an existing file: a session log is never reused or
        overwritten.
        """
        if not is_ulid(session):
            raise AuditError(f"session id is not a ULID: {session!r}")
        if fsync_interval_s < 0:
            raise AuditError("fsync_interval_s must not be negative")
        path = Path(path)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_APPEND | os.O_CLOEXEC
        try:
            fd = os.open(path, flags, 0o600)
        except FileExistsError:
            raise AuditError(f"refusing to overwrite existing audit log {path}") from None
        except OSError as exc:
            raise AuditError(f"cannot create audit log {path}: {exc.strerror}") from None
        _fsync_dir(path.parent)
        log = cls(fd, path, session, clock, fsync_interval_s)
        try:
            log.append(FIRST_EVENT, Severity.INFO, data, state=state)
        except Exception:
            # Nothing was written: remove the empty file so the session can retry.
            log._abandon()
            path.unlink(missing_ok=True)
            raise
        return log

    @classmethod
    def resume(cls, path: Path, clock: Clock, *, fsync_interval_s: float = 1.0) -> AuditLog:
        """Reopen the log of a session the daemon did not close (SDD 8.3 R-4).

        The existing chain is verified first; a log with any integrity error,
        a torn last line or that is already closed is never appended to.
        """
        from fieldimager.audit.verify import verify_log  # circular at import time

        path = Path(path)
        report = verify_log(path)
        if not report.valid:
            raise AuditError(f"cannot resume {path}: {report.errors[0]}")
        if report.closed:
            raise AuditError(f"cannot resume {path}: the session is already closed")
        if report.session is None or report.final_hash is None:  # pragma: no cover
            raise AuditError(f"cannot resume {path}: empty log")
        try:
            fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CLOEXEC)
        except OSError as exc:
            raise AuditError(f"cannot reopen audit log {path}: {exc.strerror}") from None
        log = cls(fd, path, report.session, clock, fsync_interval_s)
        log._seq = report.events
        log._prev = report.final_hash
        return log

    # -- properties ---------------------------------------------------------

    @property
    def path(self) -> Path:
        return self._path

    @property
    def session(self) -> str:
        return self._session

    @property
    def seq(self) -> int:
        """Sequence number of the last event written."""
        return self._seq

    @property
    def last_hash(self) -> str:
        return self._prev

    @property
    def closed(self) -> bool:
        return self._fd is None

    @property
    def anchor(self) -> Anchor | None:
        return self._anchor

    # -- writing ------------------------------------------------------------

    def append(
        self,
        event: str,
        sev: Severity | str = Severity.INFO,
        data: Mapping[str, Any] | None = None,
        *,
        state: str | None = None,
        port: str | None = None,
        dev: str | None = None,
        id_path: str | None = None,
    ) -> dict[str, Any]:
        """Append one event and return it as written (including ``hash``)."""
        severity = _severity(sev)
        if not is_known(event):
            raise UnknownEventError(f"event {event!r} is not in the catalog (SDD 15.4)")
        if event == FIRST_EVENT and self._seq != 0:
            raise AuditError(f"{FIRST_EVENT} can only be the first event")
        if event == LAST_EVENT:
            raise AuditError(f"use close() to write {LAST_EVENT}")
        return self._append(event, severity, data, state, port, dev, id_path)

    def _append(
        self,
        event: str,
        severity: Severity,
        data: Mapping[str, Any] | None,
        state: str | None,
        port: str | None,
        dev: str | None,
        id_path: str | None,
    ) -> dict[str, Any]:
        payload = _plain_data(data)
        with self._lock:
            self._check_writable()
            record: dict[str, Any] = {
                "seq": self._seq + 1,
                "ts": format_ts(self._clock.now()),
                "mono_ns": self._clock.mono_ns(),
                "session": self._session,
                "event": event,
                "sev": severity.name,
                "data": payload,
                "prev": self._prev,
            }
            for key, value in zip(_OPTIONAL_FIELDS, (state, port, dev, id_path), strict=True):
                if value is not None:
                    if not isinstance(value, str):
                        raise AuditError(f"{key} must be a string")
                    record[key] = value
            try:
                record["hash"] = chain.event_hash(self._prev, record)
                line = (chain.canonical(record) + "\n").encode("utf-8")
            except (TypeError, ValueError) as exc:
                raise AuditError(f"event data is not valid JSON: {exc}") from None

            self._write(line)
            self._seq = record["seq"]
            self._prev = record["hash"]
            self._dirty = True
            if severity >= Severity.CRITICAL or event in DURABLE_EVENTS:
                self._sync_locked()
            else:
                self._sync_if_due_locked()
            return record

    def sync(self) -> None:
        """Force pending events to stable storage."""
        with self._lock:
            self._check_writable()
            self._sync_locked()

    def sync_if_due(self) -> None:
        """Sync if events are pending for longer than the interval."""
        with self._lock:
            if self._fd is None or self._failed:
                return
            self._sync_if_due_locked()

    def close(
        self,
        data: Mapping[str, Any] | None = None,
        *,
        state: str | None = None,
    ) -> Anchor:
        """Write ``SESSION_CLOSED``, close the file and write the anchor."""
        with self._lock:  # held throughout, so no event can slip in after SESSION_CLOSED
            self._append(LAST_EVENT, Severity.INFO, data, state, None, None, None)
            fd, self._fd = self._require_fd(), None
            os.close(fd)
            try:
                anchor = Anchor(
                    session=self._session,
                    events=self._seq,
                    final_hash=self._prev,
                    file_sha256=_file_sha256(self._path),
                    log_name=self._path.name,
                )
                _write_atomic(anchor_path_for(self._path), anchor.render())
            except OSError as exc:
                raise AuditError(f"cannot write the audit anchor: {exc.strerror}") from None
            self._anchor = anchor
            return anchor

    # -- internals ----------------------------------------------------------

    def _check_writable(self) -> None:
        if self._failed:
            raise AuditError(f"audit log unusable after an earlier failure: {self._failed}")
        if self._fd is None:
            raise AuditClosedError("audit log is closed")

    def _require_fd(self) -> int:
        if self._fd is None:
            raise AuditClosedError("audit log is closed")
        return self._fd

    def _write(self, line: bytes) -> None:
        fd = self._require_fd()
        view = memoryview(line)
        try:
            while view:
                written = os.write(fd, view)
                view = view[written:]
        except OSError as exc:
            self._failed = f"write failed: {exc.strerror}"
            raise AuditError(f"cannot write audit log {self._path}: {exc.strerror}") from None

    def _sync_locked(self) -> None:
        if not self._dirty:
            return
        try:
            os.fsync(self._require_fd())
        except OSError as exc:
            self._failed = f"fsync failed: {exc.strerror}"
            raise AuditError(f"cannot sync audit log {self._path}: {exc.strerror}") from None
        self._dirty = False
        self._last_sync_ns = self._clock.mono_ns()

    def _sync_if_due_locked(self) -> None:
        if self._dirty and self._clock.mono_ns() - self._last_sync_ns >= self._interval_ns:
            self._sync_locked()

    def _abandon(self) -> None:
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None


def _severity(sev: Severity | str) -> Severity:
    if isinstance(sev, Severity):
        return sev
    try:
        return Severity[sev]
    except KeyError:
        raise AuditError(f"unknown severity {sev!r}") from None


def _plain_data(data: Mapping[str, Any] | None) -> dict[str, Any]:
    if data is None:
        return {}
    if not isinstance(data, Mapping):
        raise AuditError("event data must be a mapping")
    if not all(isinstance(k, str) for k in data):
        raise AuditError("event data keys must be strings")
    return dict(data)


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def _write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_CLOEXEC, 0o600)
    try:
        os.write(fd, text.encode("utf-8"))
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, path)
    _fsync_dir(path.parent)


def _fsync_dir(directory: Path) -> None:
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
