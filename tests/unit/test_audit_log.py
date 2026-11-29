import errno
import json
import os
import stat
import threading

import pytest

from fieldimager.audit import chain
from fieldimager.audit import log as audit_log
from fieldimager.audit.events import Severity
from fieldimager.audit.log import AuditLog, anchor_path_for
from fieldimager.audit.verify import verify_log
from fieldimager.core.errors import AuditClosedError, AuditError, UnknownEventError

pytestmark = pytest.mark.req("FR-023")


def read_events(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def log_path(tmp_path):
    return tmp_path / "audit_log.jsonl"


@pytest.fixture
def log(log_path, session_id, clock):
    return AuditLog.create(log_path, session_id, clock, data={"version": "1.0.0"}, state="BOOT")


@pytest.mark.req("NFR-006")
def test_create_writes_session_opened_with_all_fields(log, log_path, session_id):
    (event,) = read_events(log_path)
    assert event["seq"] == 1
    assert event["event"] == "SESSION_OPENED"
    assert event["sev"] == "INFO"
    assert event["session"] == session_id
    assert event["state"] == "BOOT"
    assert event["data"] == {"version": "1.0.0"}
    assert event["ts"] == "2026-01-01T12:00:00.000-03:00"
    assert event["mono_ns"] == 1_000_000_000
    assert event["prev"] == chain.genesis(session_id)
    assert event["hash"] == chain.event_hash(event["prev"], event)
    assert log.seq == 1 and log.last_hash == event["hash"]


def test_events_are_chained_and_lines_are_canonical(log, log_path, clock):
    clock.advance(0.25)
    written = log.append(
        "SOURCE_STATE_CHECK",
        Severity.INFO,
        {"ro": True, "parts_ro": [True, True], "mounted": False, "holders": 0},
        state="ACQUIRING",
        port="SOURCE",
        dev="/dev/sda",
        id_path="platform-xhci-hcd.0-usb-0:1:1.0",
    )
    lines = log_path.read_text(encoding="utf-8").splitlines()
    first, second = (json.loads(line) for line in lines)
    assert second == written
    assert second["seq"] == 2
    assert second["prev"] == first["hash"]
    assert second["mono_ns"] == 1_250_000_000
    assert lines[1] == chain.canonical(second)


def test_optional_fields_are_omitted_when_not_given(log, log_path):
    event = log.append("HEALTH_SAMPLE", "DEBUG", {"temp_c": 51.5})
    assert set(event) == {"seq", "ts", "mono_ns", "session", "event", "sev", "data", "prev", "hash"}
    assert event["sev"] == "DEBUG"


def test_unicode_is_written_as_utf8(log, log_path):
    log.append("ACQ_OPTIONS_SET", data={"operator": "João Conceição"})
    assert "João Conceição" in log_path.read_text(encoding="utf-8")


def test_file_is_private_and_never_overwritten(log, log_path, session_id, clock):
    assert stat.S_IMODE(os.stat(log_path).st_mode) == 0o600
    with pytest.raises(AuditError, match="refusing to overwrite"):
        AuditLog.create(log_path, session_id, clock)


def test_create_rejects_bad_session_and_missing_directory(tmp_path, clock, session_id):
    with pytest.raises(AuditError, match="ULID"):
        AuditLog.create(tmp_path / "a.jsonl", "not-a-ulid", clock)
    with pytest.raises(AuditError, match="cannot create"):
        AuditLog.create(tmp_path / "missing" / "a.jsonl", session_id, clock)
    with pytest.raises(AuditError):
        AuditLog.create(tmp_path / "a.jsonl", session_id, clock, fsync_interval_s=-1)


def test_create_cleans_up_when_first_event_is_invalid(tmp_path, clock, session_id):
    path = tmp_path / "a.jsonl"
    with pytest.raises(AuditError):
        AuditLog.create(path, session_id, clock, data={"bad": object()})
    assert not path.exists()


def test_unknown_events_and_severities_are_refused(log):
    with pytest.raises(UnknownEventError):
        log.append("SOMETHING_HAPPENED")
    with pytest.raises(AuditError, match="severity"):
        log.append("HEALTH_SAMPLE", "LOUD")


def test_session_boundaries_cannot_be_appended(log):
    with pytest.raises(AuditError, match="first event"):
        log.append("SESSION_OPENED")
    with pytest.raises(AuditError, match="close"):
        log.append("SESSION_CLOSED")


@pytest.mark.parametrize(
    "data",
    [{"x": object()}, {"x": float("inf")}, {1: "int key"}, ["not", "a", "mapping"]],
)
def test_invalid_data_is_refused_without_breaking_the_chain(log, log_path, data):
    before = (log.seq, log.last_hash, log_path.read_bytes())
    with pytest.raises(AuditError):
        log.append("HEALTH_SAMPLE", data=data)
    assert (log.seq, log.last_hash, log_path.read_bytes()) == before
    log.append("HEALTH_SAMPLE", data={"ok": True})
    assert verify_log(log_path).valid


def test_context_fields_must_be_strings(log):
    with pytest.raises(AuditError, match="port"):
        log.append("DEVICE_ADDED", port=1)


def test_close_writes_session_closed_and_anchor(log, log_path, session_id):
    log.append("ACQ_STARTED")
    anchor = log.close({"result": "ok"}, state="COMPLETED")
    events = read_events(log_path)
    assert events[-1]["event"] == "SESSION_CLOSED"
    assert events[-1]["state"] == "COMPLETED"
    assert anchor.events == 3
    assert anchor.final_hash == events[-1]["hash"]
    assert log.closed and log.anchor == anchor

    text = anchor_path_for(log_path).read_text(encoding="utf-8")
    assert text.splitlines() == [
        "# FieldImager audit anchor v1",
        f"# session {session_id}",
        "# events 3",
        f"# final_hash {anchor.final_hash}",
        f"{anchor.file_sha256}  audit_log.jsonl",
    ]
    assert not (log_path.parent / "audit_log.sha256.tmp").exists()


def test_anchor_write_failure_is_an_audit_error(log, monkeypatch):
    def broken(path, text):
        raise OSError(errno.EROFS, "Read-only file system")

    monkeypatch.setattr(audit_log, "_write_atomic", broken)
    with pytest.raises(AuditError, match="anchor"):
        log.close()
    assert log.closed


def test_closed_log_refuses_more_events(log):
    log.close()
    with pytest.raises(AuditClosedError):
        log.append("HEALTH_SAMPLE")
    with pytest.raises(AuditClosedError):
        log.sync()
    with pytest.raises(AuditClosedError):
        log.close()
    log.sync_if_due()  # no-op, never raises


@pytest.fixture
def fsyncs(monkeypatch):
    calls = []
    real = os.fsync

    def counting(fd):
        calls.append(fd)
        real(fd)

    monkeypatch.setattr(audit_log.os, "fsync", counting)
    return calls


@pytest.mark.req("NFR-004")
def test_critical_and_state_events_are_synced_immediately(log, fsyncs):
    log.append("HEALTH_SAMPLE")
    assert fsyncs == []
    log.append("PROTECTION_FAULT", Severity.CRITICAL)
    assert len(fsyncs) == 1
    log.append("STATE_CHANGED", data={"from": "ACQUIRING", "to": "SESSION_COMPROMISED"})
    assert len(fsyncs) == 2


@pytest.mark.req("NFR-004")
def test_other_events_are_synced_at_most_once_per_interval(log, clock, fsyncs):
    log.append("HEALTH_SAMPLE")
    log.sync_if_due()
    assert fsyncs == []
    clock.advance(1.0)
    log.sync_if_due()
    assert len(fsyncs) == 1
    log.sync_if_due()  # nothing pending
    assert len(fsyncs) == 1
    clock.advance(1.0)
    log.append("HEALTH_SAMPLE")  # due: synced by append itself
    assert len(fsyncs) == 2
    log.append("HEALTH_SAMPLE")
    log.sync()
    assert len(fsyncs) == 3


@pytest.mark.req("NFR-004")
def test_write_failure_makes_the_log_unusable(log, monkeypatch):
    def full(fd, data):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(audit_log.os, "write", full)
    with pytest.raises(AuditError, match="No space"):
        log.append("HEALTH_SAMPLE")
    monkeypatch.undo()
    with pytest.raises(AuditError, match="earlier failure"):
        log.append("HEALTH_SAMPLE")
    log.sync_if_due()  # silently ignored once failed


@pytest.mark.req("NFR-004")
def test_fsync_failure_makes_the_log_unusable(log, monkeypatch):
    def broken(fd):
        raise OSError(errno.EIO, "Input/output error")

    monkeypatch.setattr(audit_log.os, "fsync", broken)
    with pytest.raises(AuditError, match="Input/output"):
        log.append("PROTECTION_FAULT", Severity.CRITICAL)
    monkeypatch.undo()
    with pytest.raises(AuditError, match="earlier failure"):
        log.sync()


def test_short_writes_are_completed(log, log_path, monkeypatch):
    real = os.write
    monkeypatch.setattr(audit_log.os, "write", lambda fd, data: real(fd, bytes(data[:7])))
    log.append("HEALTH_SAMPLE", data={"padding": "x" * 100})
    monkeypatch.undo()
    assert verify_log(log_path).valid


def test_concurrent_appends_keep_a_valid_chain(log, log_path):
    def worker(n):
        for i in range(50):
            log.append("HEALTH_SAMPLE", data={"worker": n, "i": i})

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    log.close()
    report = verify_log(log_path, anchor=anchor_path_for(log_path))
    assert report.complete, report.errors
    assert report.events == 202


@pytest.mark.req("NFR-004")
def test_resume_continues_the_chain(log, log_path, clock):
    log.append("ACQ_STARTED")
    # The daemon dies here: the file is left open, never closed.
    resumed = AuditLog.resume(log_path, clock)
    assert resumed.seq == 2 and resumed.session == log.session
    resumed.append("SESSION_INTERRUPTED", Severity.WARNING, {"reason": "daemon restart"})
    resumed.close({"outcome": "interrupted"})
    report = verify_log(log_path, anchor=anchor_path_for(log_path))
    assert report.complete, report.errors
    assert report.events == 4


def test_resume_refuses_closed_tampered_or_missing_logs(log, log_path, clock, tmp_path):
    log.close()
    with pytest.raises(AuditError, match="already closed"):
        AuditLog.resume(log_path, clock)
    log_path.write_text(log_path.read_text().replace("SESSION_CLOSED", "SESSION_OPENED"))
    with pytest.raises(AuditError, match="cannot resume"):
        AuditLog.resume(log_path, clock)
    with pytest.raises(AuditError, match="cannot resume"):
        AuditLog.resume(tmp_path / "missing.jsonl", clock)
