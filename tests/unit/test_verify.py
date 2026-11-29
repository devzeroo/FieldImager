"""Tampering cases of SDD 21.2: change a line, remove an event, reorder, truncate."""

import hashlib
import json
import shutil
import subprocess

import pytest

from fieldimager.audit import chain
from fieldimager.audit.log import AuditLog, anchor_path_for
from fieldimager.audit.verify import AnchorFormatError, normalize_prefix, parse_anchor, verify_log

pytestmark = pytest.mark.req("FR-023", "ADR-004")


@pytest.fixture
def closed_log(tmp_path, session_id, clock):
    path = tmp_path / "audit_log.jsonl"
    log = AuditLog.create(path, session_id, clock, data={"version": "1.0.0"})
    for i in range(8):
        clock.advance(0.5)
        log.append("SOURCE_STATE_CHECK", data={"ro": True, "i": i}, port="SOURCE")
    log.close({"result": "ok"})
    return path


@pytest.fixture
def open_log(tmp_path, session_id, clock):
    path = tmp_path / "audit_log.jsonl"
    log = AuditLog.create(path, session_id, clock)
    log.append("HEALTH_SAMPLE")
    return path


def lines(path):
    return path.read_text(encoding="utf-8").splitlines(keepends=True)


def write(path, chunks):
    path.write_text("".join(chunks), encoding="utf-8")


def reseal(records, session):
    """What a careful forger would do: recompute every prev and hash."""
    prev = chain.genesis(session)
    out = []
    for seq, record in enumerate(records, start=1):
        record = {k: v for k, v in record.items() if k != "hash"}
        record["seq"], record["prev"] = seq, prev
        record["hash"] = prev = chain.event_hash(prev, record)
        out.append(chain.canonical(record) + "\n")
    return out


def messages(report):
    return " | ".join(str(p) for p in report.errors)


def test_untouched_closed_log_is_complete(closed_log):
    report = verify_log(closed_log, anchor=anchor_path_for(closed_log))
    assert report.valid and report.complete and report.closed, messages(report)
    assert report.events == 10
    assert report.warnings == []
    assert report.final_hash == json.loads(lines(closed_log)[-1])["hash"]
    assert report.file_sha256 == hashlib.sha256(closed_log.read_bytes()).hexdigest()


def test_without_anchor_the_chain_is_valid_but_not_complete(closed_log):
    report = verify_log(closed_log)
    assert report.valid and not report.complete
    assert "not anchored" in str(report.warnings)


def test_open_log_is_valid_but_not_closed(open_log):
    report = verify_log(open_log)
    assert report.valid and not report.closed and not report.complete
    assert "not closed" in str(report.warnings)


def test_changed_field_is_reported_on_that_line_only(closed_log):
    content = lines(closed_log)
    content[3] = content[3].replace('"ro":true', '"ro":false')
    write(closed_log, content)
    report = verify_log(closed_log, anchor=anchor_path_for(closed_log))
    line_errors = [p for p in report.errors if p.line is not None]
    assert [p.line for p in line_errors] == [4]
    assert "hash mismatch" in line_errors[0].message
    assert "file SHA-256 differs" in messages(report)


def test_removed_event_is_detected(closed_log):
    content = lines(closed_log)
    del content[4]
    write(closed_log, content)
    report = verify_log(closed_log)
    assert not report.valid
    assert "sequence number 6, expected 5" in messages(report)
    assert "prev does not match" in messages(report)


def test_reordered_events_are_detected(closed_log):
    content = lines(closed_log)
    content[2], content[3] = content[3], content[2]
    write(closed_log, content)
    report = verify_log(closed_log)
    assert not report.valid
    assert "sequence number" in messages(report)
    assert "prev does not match" in messages(report)


def test_duplicated_event_is_detected(closed_log):
    content = lines(closed_log)
    content.insert(3, content[2])
    write(closed_log, content)
    assert not verify_log(closed_log).valid


def test_truncated_end_is_caught_by_the_anchor(closed_log):
    write(closed_log, lines(closed_log)[:-3])
    without_anchor = verify_log(closed_log)
    assert without_anchor.valid and not without_anchor.complete  # chain alone cannot tell
    report = verify_log(closed_log, anchor=anchor_path_for(closed_log))
    assert not report.valid
    assert "final chain hash differs" in messages(report)
    assert "10 events recorded, 7 found" in messages(report)


def test_resealed_forgery_is_caught_by_the_anchor_and_the_noted_hash(closed_log, session_id):
    records = [json.loads(line) for line in lines(closed_log)]
    noted = records[-1]["hash"]  # what the operator copied from screen S7
    records[3]["data"]["ro"] = False
    write(closed_log, reseal(records, session_id))
    assert verify_log(closed_log).valid  # internally consistent forgery
    assert not verify_log(closed_log, anchor=anchor_path_for(closed_log)).valid
    report = verify_log(closed_log, expect_final=chain.group_hex(noted[:16]))
    assert not report.valid
    assert "does not match the noted value" in messages(report)


def test_noted_prefix_confirms_the_end(closed_log):
    final = json.loads(lines(closed_log)[-1])["hash"]
    report = verify_log(closed_log, expect_final=chain.group_hex(final[:16]).upper())
    assert report.complete and report.prefix_checked


@pytest.mark.parametrize("noted", ["abc", "zzzzzzzzzzzzzzzz", ""])
def test_noted_prefix_must_be_long_enough_hex(closed_log, noted):
    report = verify_log(closed_log, expect_final=noted)
    assert not report.valid
    assert "at least 8 hex" in messages(report)


def test_normalize_prefix():
    assert normalize_prefix(" C1D7 9F2C-0A1B ") == "c1d79f2c0a1b"


def test_torn_final_line_is_reported(open_log):
    content = lines(open_log)
    write(open_log, [*content[:-1], content[-1][: len(content[-1]) // 2]])
    report = verify_log(open_log)
    assert not report.valid
    assert "line 2: final line is incomplete" in messages(report)


def test_complete_final_line_without_newline_is_reported(open_log):
    open_log.write_bytes(open_log.read_bytes().rstrip(b"\n"))
    report = verify_log(open_log)
    assert [str(p) for p in report.errors] == [
        "line 2: final line is incomplete (no newline): torn write?"
    ]


def test_non_canonical_bytes_are_reported(closed_log):
    content = lines(closed_log)
    record = json.loads(content[2])
    content[2] = json.dumps(record, sort_keys=True) + "\n"  # spaces after separators
    write(closed_log, content)
    report = verify_log(closed_log)
    assert [str(p) for p in report.errors] == [
        "line 3: line is not in canonical form (bytes were edited)"
    ]


def test_duplicate_keys_are_rejected(closed_log):
    content = lines(closed_log)
    content[2] = content[2].replace('{"data"', '{"data":{},"data"', 1)
    write(closed_log, content)
    assert "duplicate key 'data'" in messages(verify_log(closed_log))


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda r: r.pop("ts"), "missing field(s): ts"),
        (lambda r: r.update(extra=1), "unknown field(s): extra"),
        (lambda r: r.update(seq="2"), "seq must be a non-negative integer"),
        (lambda r: r.update(seq=True), "seq must be a non-negative integer"),
        (lambda r: r.update(mono_ns=-1), "mono_ns must be a non-negative integer"),
        (lambda r: r.update(event=1), "event must be a string"),
        (lambda r: r.update(port=1), "port must be a string"),
        (lambda r: r.update(data=[]), "data must be an object"),
        (lambda r: r.update(ts="yesterday"), "bad timestamp"),
        (lambda r: r.update(ts="2026-01-01T12:00:00"), "bad timestamp"),
        (lambda r: r.update(session="nope"), "session is not a ULID"),
        (lambda r: r.update(event="MADE_UP"), "unknown event 'MADE_UP'"),
        (lambda r: r.update(sev="LOUD"), "unknown severity 'LOUD'"),
        (lambda r: r.update(hash="ABC"), "hash is not a SHA-256 hex digest"),
    ],
)
def test_malformed_events_are_rejected(closed_log, mutate, expected):
    content = lines(closed_log)
    record = json.loads(content[2])
    mutate(record)
    content[2] = chain.canonical(record) + "\n"
    write(closed_log, content)
    assert expected in messages(verify_log(closed_log))


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (b"", "log is empty"),
        (b"\xff\xfe\n", "not valid UTF-8"),
        (b"[1, 2]\n", "not a JSON object"),
        (b"{nope\n", "not valid JSON"),
        (b'{"x": NaN}\n', "not valid JSON"),
    ],
)
def test_garbage_is_rejected(tmp_path, raw, expected):
    path = tmp_path / "audit_log.jsonl"
    path.write_bytes(raw)
    report = verify_log(path)
    assert not report.valid
    assert expected in messages(report)


def test_missing_file(tmp_path):
    report = verify_log(tmp_path / "absent.jsonl")
    assert "cannot read log" in messages(report)


def test_first_event_must_be_session_opened(closed_log, session_id):
    records = [json.loads(line) for line in lines(closed_log)][1:]
    write(closed_log, reseal(records, session_id))
    assert "first event is SOURCE_STATE_CHECK" in messages(verify_log(closed_log))


def test_nothing_may_follow_session_closed(closed_log, session_id):
    records = [json.loads(line) for line in lines(closed_log)]
    records.append({**records[2]})
    write(closed_log, reseal(records, session_id))
    report = verify_log(closed_log)
    assert "event after SESSION_CLOSED" in messages(report)
    assert not report.closed


def test_session_change_is_detected(closed_log, session_id):
    records = [json.loads(line) for line in lines(closed_log)]
    records[5]["session"] = "01JE5K7Q3M8V2T6N4R9W0XYZAC"
    write(closed_log, reseal(records, session_id))
    assert "session changed" in messages(verify_log(closed_log))


def test_parse_error_on_first_line_does_not_crash(closed_log):
    content = lines(closed_log)
    content[0] = "garbage\n"
    write(closed_log, content)
    report = verify_log(closed_log)
    assert "line 1: line is not valid JSON" in messages(report)
    assert report.events == 9


def test_monotonic_clock_going_backwards_is_a_warning(closed_log, session_id):
    records = [json.loads(line) for line in lines(closed_log)]
    records[6]["mono_ns"] = 1
    write(closed_log, reseal(records, session_id))
    report = verify_log(closed_log)
    assert report.valid
    assert "line 7: monotonic clock went backwards" in str(report.warnings[0])


def test_anchor_problems(closed_log, tmp_path):
    anchor = anchor_path_for(closed_log)
    report = verify_log(closed_log, anchor=tmp_path / "missing.sha256")
    assert "cannot read anchor" in messages(report)

    anchor.write_text("not an anchor\n", encoding="utf-8")
    assert "malformed: missing anchor header" in messages(verify_log(closed_log, anchor=anchor))


def test_anchor_naming_another_file_is_a_warning(closed_log):
    anchor = anchor_path_for(closed_log)
    anchor.write_text(anchor.read_text().replace("  audit_log.jsonl", "  other.jsonl"))
    report = verify_log(closed_log, anchor=anchor)
    assert report.complete
    assert "anchor names 'other.jsonl'" in str(report.warnings)


def test_anchor_with_other_session_is_an_error(closed_log, session_id):
    anchor = anchor_path_for(closed_log)
    anchor.write_text(anchor.read_text().replace(session_id, "01JE5K7Q3M8V2T6N4R9W0XYZAC"))
    assert "session id differs" in messages(verify_log(closed_log, anchor=anchor))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("# FieldImager audit anchor v1\n", "exactly one checksum line"),
        ("# FieldImager audit anchor v1\nabc  x\n", "bad checksum line"),
        ("# FieldImager audit anchor v1\n# events 1\n# events 2\n", "duplicate anchor field"),
        (f"# FieldImager audit anchor v1\n# events x\n{'a' * 64}  f\n", "not a number"),
        (f"# FieldImager audit anchor v1\n# final_hash 12\n{'a' * 64}  f\n", "not a SHA-256"),
    ],
)
def test_parse_anchor_rejects_malformed_files(text, expected):
    with pytest.raises(AnchorFormatError, match=expected):
        parse_anchor(text)


def test_anchor_without_final_hash_is_an_error(closed_log):
    anchor = anchor_path_for(closed_log)
    kept = [line for line in anchor.read_text().splitlines() if "final_hash" not in line]
    anchor.write_text("\n".join(kept) + "\n")
    assert "anchor has no final hash" in messages(verify_log(closed_log, anchor=anchor))


@pytest.mark.skipif(shutil.which("sha256sum") is None, reason="needs GNU sha256sum")
def test_anchor_is_accepted_by_sha256sum(closed_log):
    result = subprocess.run(
        ["sha256sum", "--strict", "-c", "audit_log.sha256"],  # noqa: S607
        cwd=closed_log.parent,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "audit_log.jsonl: OK" in result.stdout
