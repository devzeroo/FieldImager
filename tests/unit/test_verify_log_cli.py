import json

import pytest

from fieldimager.audit.chain import group_hex
from fieldimager.audit.log import AuditLog, anchor_path_for
from fieldimager.tools import verify_log as cli

pytestmark = pytest.mark.req("FR-023")


@pytest.fixture
def closed_log(tmp_path, session_id, clock):
    path = tmp_path / "audit_log.jsonl"
    log = AuditLog.create(path, session_id, clock)
    log.append("ACQ_STARTED")
    log.close()
    return path


def run(capsys, *args):
    code = cli.main([str(a) for a in args])
    out = capsys.readouterr()
    return code, out.out, out.err


def test_verified_with_default_anchor(closed_log, capsys):
    code, out, _ = run(capsys, closed_log)
    assert code == cli.EXIT_VERIFIED
    assert "RESULT: VERIFIED" in out
    assert "Events:       3" in out
    assert f"matched ({anchor_path_for(closed_log)})" in out


def test_no_anchor_means_incomplete(closed_log, capsys):
    code, out, _ = run(capsys, closed_log, "--no-anchor")
    assert code == cli.EXIT_INCOMPLETE
    assert "Anchor:       none" in out
    assert "RESULT: INCOMPLETE" in out


def test_expect_final_alone_completes_verification(closed_log, capsys):
    final = closed_log.read_text().splitlines()[-1]
    prefix = group_hex(json.loads(final)["hash"][:16])
    code, out, _ = run(capsys, closed_log, "--no-anchor", "--expect-final", prefix)
    assert code == cli.EXIT_VERIFIED
    assert "Noted hash:   matched" in out


def test_tampered_log_is_invalid(closed_log, capsys):
    text = closed_log.read_text().replace("ACQ_STARTED", "ACQ_ABORTED")
    closed_log.write_text(text)
    code, out, _ = run(capsys, closed_log)
    assert code == cli.EXIT_INVALID
    assert "RESULT: INVALID" in out
    assert "NOT matched" in out
    assert "line 2: hash mismatch" in out


def test_json_output(closed_log, capsys):
    code, out, _ = run(capsys, closed_log, "--json")
    payload = json.loads(out)
    assert code == 0
    assert payload["result"] == "VERIFIED"
    assert payload["events"] == 3
    assert payload["anchor"] == str(anchor_path_for(closed_log))


def test_missing_file_is_a_usage_error(tmp_path, capsys):
    code, _, err = run(capsys, tmp_path / "absent.jsonl")
    assert code == cli.EXIT_USAGE
    assert "no such file" in err


def test_long_error_lists_are_capped(tmp_path, capsys):
    path = tmp_path / "audit_log.jsonl"
    path.write_text("x\n" * 60)
    code, out, _ = run(capsys, path)
    assert code == cli.EXIT_INVALID
    assert "... and 10 more" in out
