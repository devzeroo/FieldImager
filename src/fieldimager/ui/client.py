"""Socket client for the daemon, exposed to QML as ``daemon`` (SDD 10).

The UI keeps no state of its own (SDD 8.3 R-3): ``snap`` is the daemon's
snapshot from ``hello``, updated in place by every pushed topic. After a
disconnect the client reconnects and asks for a fresh snapshot.
"""

from __future__ import annotations

import json
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtNetwork import QLocalSocket

from fieldimager.core import protocol as p

RECONNECT_MS = 1000


class DaemonClient(QObject):
    snapChanged = Signal()
    connectedChanged = Signal()
    result = Signal(int, bool, "QVariantMap", "QVariantMap")  # id, ok, data, error

    def __init__(self, socket_path: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._path = socket_path
        self._snap: dict[str, Any] = {}
        self._connected = False
        self._next_id = 1
        self._buffer = b""
        self._hello_id = 0
        self._socket = QLocalSocket(self)
        self._socket.readyRead.connect(self._read)
        self._socket.connected.connect(self._on_connected)
        self._socket.disconnected.connect(self._on_disconnected)
        self._socket.errorOccurred.connect(lambda _err: self._schedule())
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._connect)

    def start(self) -> None:
        self._connect()

    # -- QML API -------------------------------------------------------------------

    @Property("QVariantMap", notify=snapChanged)
    def snap(self) -> dict[str, Any]:
        return self._snap

    @Property(bool, notify=connectedChanged)
    def connected(self) -> bool:
        return self._connected

    @Slot(str, result=int)
    @Slot(str, "QVariantMap", result=int)
    def send(self, cmd: str, args: dict[str, Any] | None = None) -> int:
        msg_id = self._next_id
        self._next_id += 1
        if self._socket.state() != QLocalSocket.LocalSocketState.ConnectedState:
            return 0
        self._socket.write(p.command(msg_id, cmd, _plain(args or {})))
        self._socket.flush()
        return msg_id

    # -- internals -----------------------------------------------------------------

    def _connect(self) -> None:
        if self._socket.state() == QLocalSocket.LocalSocketState.UnconnectedState:
            self._socket.connectToServer(self._path)

    def _schedule(self) -> None:
        if not self._timer.isActive():
            self._timer.start(RECONNECT_MS)

    def _on_connected(self) -> None:
        self._hello_id = self.send("hello", {"client": "ui"})

    def _on_disconnected(self) -> None:
        if self._connected:
            self._connected = False
            self.connectedChanged.emit()
        self._buffer = b""
        self._schedule()

    def _read(self) -> None:
        self._buffer += bytes(self._socket.readAll().data())
        while b"\n" in self._buffer:
            line, self._buffer = self._buffer.split(b"\n", 1)
            if not line:
                continue
            try:
                message = json.loads(line)
            except ValueError:
                continue
            self._handle(message)
        if len(self._buffer) > p.MAX_MESSAGE:
            self._buffer = b""
            self._socket.abort()

    def _handle(self, message: dict[str, Any]) -> None:
        kind = message.get("type")
        if kind == "event":
            topic = message.get("topic")
            if isinstance(topic, str):
                self._snap = {**self._snap, topic: message.get("data")}
                self.snapChanged.emit()
        elif kind == "result":
            msg_id = message.get("id") or 0
            ok = bool(message.get("ok"))
            if msg_id == self._hello_id and ok:
                self._snap = dict(message.get("data") or {})
                self.snapChanged.emit()
                if not self._connected:
                    self._connected = True
                    self.connectedChanged.emit()
            self.result.emit(msg_id, ok, message.get("data") or {}, message.get("error") or {})


def _plain(value: Any) -> Any:
    """QJSValue/QVariant containers arrive as dicts and lists; keep JSON types only."""
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, float) and value.is_integer() and abs(value) < 2**53:
        return value
    return value
