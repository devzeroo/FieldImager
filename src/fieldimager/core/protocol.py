"""UI to daemon protocol (SDD 10): JSON lines over a Unix socket.

Shared by the daemon and the UI. Every message is one UTF-8 JSON object per
line, at most ``MAX_MESSAGE`` bytes including the newline, with ``"v": 1``.

    {"v":1,"type":"cmd","id":17,"cmd":"set_options","args":{...}}
    {"v":1,"type":"result","id":17,"ok":true,"data":{}}
    {"v":1,"type":"result","id":18,"ok":false,"error":{"code":"INVALID_STATE","message":"..."}}
    {"v":1,"type":"event","topic":"state","data":{...}}
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from fieldimager.core.errors import FieldImagerError

VERSION = 1
MAX_MESSAGE = 64 * 1024

#: Event topics (SDD 10.3). The daemon pushes the full value of a topic each time.
TOPICS = (
    "state",
    "integrity",
    "checks",
    "source",
    "target",
    "options",
    "progress",
    "result",
    "fault",
    "protection",
    "audit_tail",
    "health",
    "alert",
    "admin",
    "clock",
    "sim",
)

_CMD_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


class ErrorCode:
    PROTOCOL_VERSION = "PROTOCOL_VERSION"
    BAD_MESSAGE = "BAD_MESSAGE"
    TOO_LARGE = "TOO_LARGE"
    UNKNOWN_COMMAND = "UNKNOWN_COMMAND"
    INVALID_STATE = "INVALID_STATE"
    INVALID_ARGS = "INVALID_ARGS"
    LOCKED_OUT = "LOCKED_OUT"
    DENIED = "DENIED"
    BUSY = "BUSY"
    INTERNAL = "INTERNAL"


class ProtocolError(FieldImagerError):
    def __init__(self, code: str, message: str, msg_id: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.msg_id = msg_id


class CommandError(FieldImagerError):
    """Raised by a command handler; becomes an ``ok: false`` result."""

    def __init__(self, code: str, message: str, data: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data or {}


@dataclass(frozen=True)
class Command:
    id: int
    cmd: str
    args: dict[str, Any] = field(default_factory=dict)


def encode(message: dict[str, Any]) -> bytes:
    line = json.dumps(message, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    data = (line + "\n").encode("utf-8")
    if len(data) > MAX_MESSAGE:
        raise ProtocolError(ErrorCode.TOO_LARGE, f"message of {len(data)} bytes")
    return data


def command(msg_id: int, cmd: str, args: dict[str, Any] | None = None) -> bytes:
    return encode({"v": VERSION, "type": "cmd", "id": msg_id, "cmd": cmd, "args": args or {}})


def result_ok(msg_id: int, data: dict[str, Any] | None = None) -> bytes:
    return encode({"v": VERSION, "type": "result", "id": msg_id, "ok": True, "data": data or {}})


def result_error(
    msg_id: int | None, code: str, message: str, data: dict[str, Any] | None = None
) -> bytes:
    error: dict[str, Any] = {"code": code, "message": message}
    if data:
        error["data"] = data
    return encode({"v": VERSION, "type": "result", "id": msg_id, "ok": False, "error": error})


def event(topic: str, data: Any) -> bytes:
    if topic not in TOPICS:
        raise ValueError(f"unknown topic {topic!r}")
    return encode({"v": VERSION, "type": "event", "topic": topic, "data": data})


def decode(line: bytes) -> dict[str, Any]:
    """Parse one line into a message object. Raises ``ProtocolError``."""
    if len(line) > MAX_MESSAGE:
        raise ProtocolError(ErrorCode.TOO_LARGE, f"message longer than {MAX_MESSAGE} bytes")
    try:
        message = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ProtocolError(ErrorCode.BAD_MESSAGE, "not a UTF-8 JSON line") from None
    if not isinstance(message, dict):
        raise ProtocolError(ErrorCode.BAD_MESSAGE, "message must be a JSON object")
    msg_id = message.get("id") if _is_id(message.get("id")) else None
    if message.get("v") != VERSION:
        raise ProtocolError(
            ErrorCode.PROTOCOL_VERSION, f"protocol version {VERSION} required", msg_id
        )
    return message


def parse_command(message: dict[str, Any]) -> Command:
    """Validate a decoded message as a command (daemon side)."""
    msg_id = message.get("id")
    if message.get("type") != "cmd":
        raise ProtocolError(ErrorCode.BAD_MESSAGE, "only commands are accepted", None)
    if not _is_id(msg_id):
        raise ProtocolError(ErrorCode.BAD_MESSAGE, "id must be a non-negative integer", None)
    name = message.get("cmd")
    if not isinstance(name, str) or not _CMD_RE.match(name):
        raise ProtocolError(ErrorCode.BAD_MESSAGE, "cmd must be a command name", msg_id)
    args = message.get("args", {})
    if not isinstance(args, dict):
        raise ProtocolError(ErrorCode.BAD_MESSAGE, "args must be an object", msg_id)
    return Command(id=msg_id, cmd=name, args=args)


def _is_id(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 2**53
