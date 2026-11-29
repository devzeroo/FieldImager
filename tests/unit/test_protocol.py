import json

import pytest

from fieldimager.core import protocol as p


def test_round_trip_command():
    raw = p.command(17, "set_options", {"format": "E01", "md5": True})
    assert raw.endswith(b"\n")
    cmd = p.parse_command(p.decode(raw))
    assert cmd == p.Command(17, "set_options", {"format": "E01", "md5": True})


def test_results_and_events():
    assert json.loads(p.result_ok(3, {"a": 1})) == {
        "v": 1,
        "type": "result",
        "id": 3,
        "ok": True,
        "data": {"a": 1},
    }
    err = json.loads(p.result_error(4, p.ErrorCode.INVALID_STATE, "no", {"x": 1}))
    assert err["ok"] is False and err["error"] == {
        "code": "INVALID_STATE",
        "message": "no",
        "data": {"x": 1},
    }
    assert json.loads(p.event("state", {"state": "BOOT"}))["topic"] == "state"
    with pytest.raises(ValueError):
        p.event("nope", {})


def test_unicode_is_kept():
    assert "Conceição".encode() in p.command(1, "set_options", {"operator": "Conceição"})


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        (b"\xff\n", "BAD_MESSAGE"),
        (b"[1]\n", "BAD_MESSAGE"),
        (b'{"v":2,"type":"cmd","id":1,"cmd":"hello"}\n', "PROTOCOL_VERSION"),
        (b'{"type":"cmd","id":1,"cmd":"hello"}\n', "PROTOCOL_VERSION"),
        (b"x" * (p.MAX_MESSAGE + 1), "TOO_LARGE"),
    ],
)
def test_decode_errors(raw, code):
    with pytest.raises(p.ProtocolError) as info:
        p.decode(raw)
    assert info.value.code == code


def test_version_error_keeps_the_id():
    with pytest.raises(p.ProtocolError) as info:
        p.decode(b'{"v":9,"id":5}')
    assert info.value.msg_id == 5


@pytest.mark.parametrize(
    "message",
    [
        {"v": 1, "type": "event", "id": 1, "cmd": "hello"},
        {"v": 1, "type": "cmd", "id": -1, "cmd": "hello"},
        {"v": 1, "type": "cmd", "id": True, "cmd": "hello"},
        {"v": 1, "type": "cmd", "id": 1, "cmd": "Hello!"},
        {"v": 1, "type": "cmd", "id": 1, "cmd": "hello", "args": []},
    ],
)
def test_bad_commands(message):
    with pytest.raises(p.ProtocolError):
        p.parse_command(message)


def test_oversized_message_is_refused_on_encode():
    with pytest.raises(p.ProtocolError):
        p.encode({"blob": "x" * p.MAX_MESSAGE})
